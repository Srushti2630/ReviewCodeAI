"""AI Code Review Assistant - Client

Supports two modes:
  Single file:   python client.py path/to/file.py
  Full scan:     python client.py --scan path/to/project/
"""

import asyncio
import json
import os
import sys
import time
from pathlib import Path
from logging_config import setup_logging, get_logger

from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain_mcp_adapters.tools import load_mcp_tools
from langchain_openai import ChatOpenAI
from langgraph.prebuilt import create_react_agent
from langchain_core.messages import HumanMessage

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

from blast_radius import GraphAdapter, compute_blast_radius, adjust_severity, compute_impact_score

SCRIPT_DIR = Path(__file__).resolve().parent

setup_logging()
logger = get_logger(__name__)


def load_env_value(key: str, env_file: str = ".env") -> str | None:
    """Load a single env var from .env file."""
    env_path = SCRIPT_DIR / env_file
    if not env_path.exists():
        return None
    with open(env_path, "r", encoding="utf-8") as fh:
        for raw_line in fh:
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            name, value = line.split("=", 1)
            if name.strip() != key:
                continue
            cleaned = value.strip().strip('"').strip("'")
            if cleaned:
                os.environ[key] = cleaned
                return cleaned
    return None


def discover_python_files(root: str) -> list[str]:
    """Recursively find all .py files, skipping hidden dirs and __pycache__."""
    py_files: list[str] = []
    skip = {".git", ".venv", "venv", "node_modules", "__pycache__", ".code-review-graph"}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in skip]
        for fname in sorted(filenames):
            if fname.endswith(".py"):
                py_files.append(os.path.join(dirpath, fname))
    return py_files


def build_server_config(project_root: str) -> dict:
    """Build MCP server configuration dynamically based on target project."""
    main_py = str(SCRIPT_DIR / "main.py")
    return {
        "demo_server": {
            "transport": "stdio",
            "command": sys.executable,
            "args": [main_py],
        },
        "code_review_graph": {
            "transport": "stdio",
            "command": sys.executable,
            "args": ["-m", "code_review_graph", "serve"],
            "cwd": project_root,
        },
    }


def parse_args():
    """Minimal arg parser.  Returns (mode, target_path)."""
    args = sys.argv[1:]
    if not args:
        path = input("Enter the file or directory path to review: ").strip()
        if os.path.isdir(path):
            return "scan", os.path.abspath(path)
        return "single", os.path.abspath(path)
    if args[0] == "--scan":
        if len(args) < 2:
            print("Usage: python client.py --scan <directory>")
            sys.exit(1)
        return "scan", os.path.abspath(args[1])
    if args[0] == "--agentic":
        if len(args) < 2:
            print("Usage: python client.py --agentic <directory>")
            sys.exit(1)
        return "agentic", os.path.abspath(args[1])
    target = os.path.abspath(args[0])
    if os.path.isdir(target):
        return "scan", target
    return "single", target


# ---------------------------------------------------------------------------
# Single-File Review
# ---------------------------------------------------------------------------

async def single_file_review(file_path: str, hf_api_key: str):
    """Review a single file using the agent (existing behaviour)."""
    project_root = os.path.dirname(file_path)
    config = build_server_config(project_root)
    with open(file_path, "r", encoding="utf-8", errors="replace") as fh:
        code = fh.read()

    client = MultiServerMCPClient(config)
    async with client.session("demo_server") as demo_session, \
               client.session("code_review_graph") as graph_session:
        tools = await load_mcp_tools(demo_session) + await load_mcp_tools(graph_session)
        logger.info("Loaded %d tools", len(tools))

        llm = ChatOpenAI(
            model="Qwen/Qwen2.5-7B-Instruct",
            temperature=0,
            api_key=hf_api_key,
            base_url="https://router.huggingface.co/v1",
        )
        agent = create_react_agent(llm, tools)
        prompt = f"""You are an expert code reviewer.

    Currently reviewing: `{file_path}`

    1. Use the `pythonreview` tool to analyze the provided code.
       - Pass `project_root` as `{project_root}` when calling `pythonreview`.
    2. Use the `code-review-graph` tools to understand relationships with other files.
    3. Check for logical bugs, security risks, or performance bottlenecks.
    4. Provide a structured report with scores and corrected code.

    Code from `{file_path}`:
    {code}
    """
        print("\nRunning AI Code Review ...\n")
        result = await agent.ainvoke({"messages": [HumanMessage(content=prompt)]})
        print("=" * 70)
        print("FINAL REVIEW REPORT")
        print("=" * 70)
        print(result["messages"][-1].content)


# ---------------------------------------------------------------------------
# Full Project Scan
# ---------------------------------------------------------------------------

async def full_project_scan(project_root: str, hf_api_key: str):
    """
    Full-project review pipeline:
      Phase 1 - Build code-review-graph
      Phase 2 - Deterministic review of every .py file via `pythonreview`
      Phase 3 - Fetch graph architecture overview & hub/bridge nodes
      Phase 4 - LLM synthesis: single call to produce a unified project report
    """
    py_files = discover_python_files(project_root)
    if not py_files:
        print(f"No Python files found in {project_root}")
        return

    logger.info("AI CODE REVIEW - FULL PROJECT SCAN")
    logger.info("Project root: %s", project_root)
    logger.info("Python files found: %d", len(py_files))

    config = build_server_config(project_root)
    client = MultiServerMCPClient(config)

    async with client.session("demo_server") as demo_session, \
               client.session("code_review_graph") as graph_session:
        demo_tools = await load_mcp_tools(demo_session)
        graph_tools = await load_mcp_tools(graph_session)
        all_tools = demo_tools + graph_tools
        logger.info("Loaded %d tools", len(all_tools))

        # --- helpers to call MCP tools directly ---
        tool_map = {t.name: t for t in all_tools}

        async def call_tool(name: str, args: dict | None = None):
            tool = tool_map.get(name)
            if not tool:
                return f"[tool '{name}' not available]"
            try:
                return await tool.ainvoke(args or {})
            except Exception as exc:
                return f"[error calling {name}: {exc}]"

        # ----------------------------------------------------------------
        # Phase 1 : Build / update the knowledge graph (subprocess)
        # ----------------------------------------------------------------
        logger.info("[Phase 1/4] Building code-review-graph ...")
        t0 = time.time()
        import subprocess
        build_proc = subprocess.run(
            [sys.executable, "-m", "code_review_graph", "build"],
            cwd=project_root,
            capture_output=True, text=True, timeout=120,
        )
        if build_proc.returncode != 0:
            logger.warning("Graph build returned code %s", build_proc.returncode)
            if build_proc.stderr:
                logger.debug("Graph build stderr: %s", build_proc.stderr[:300])
        else:
            # Extract summary line from output
            for line in build_proc.stdout.strip().splitlines():
                if "build:" in line.lower() or "nodes" in line.lower():
                    print(f"  {line.strip()}")
        logger.info("Graph built in %.1fs", time.time() - t0)

        # ----------------------------------------------------------------
        # Phase 2 : Deterministic review of every file
        # ----------------------------------------------------------------
        logger.info("[Phase 2/4] Reviewing %d files ...", len(py_files))
        all_findings: list[dict] = []
        file_summaries: list[dict] = []

        for i, fpath in enumerate(py_files, 1):
            rel = os.path.relpath(fpath, project_root)
            try:
                with open(fpath, "r", encoding="utf-8", errors="replace") as fh:
                    code = fh.read()
            except Exception:
                print(f"  [{i}/{len(py_files)}] SKIP  {rel} (unreadable)")
                continue

            if not code.strip():
                print(f"  [{i}/{len(py_files)}] SKIP  {rel} (empty)")
                continue

            raw = await call_tool(
                "pythonreview",
                {
                    "code": code,
                    "file_path": rel,
                    "project_root": project_root,
                },
            )
            if isinstance(raw, list) and len(raw) > 0 and isinstance(raw[0], dict):
                raw = raw[0].get("text", str(raw))
            try:
                payload = json.loads(raw) if isinstance(raw, str) else raw
                if not isinstance(payload, dict):
                    payload = {}
            except (json.JSONDecodeError, TypeError):
                payload = {}

            findings = payload.get("findings", [])
            summary = payload.get("summary", {})
            scores = payload.get("scores", {})

            all_findings.extend(findings)
            file_summaries.append({
                "file": rel,
                "lines": summary.get("lines_analyzed", 0),
                "total": summary.get("total_findings", 0),
                "critical": summary.get("critical_findings", 0),
                "high": summary.get("high_findings", 0),
                "score": scores.get("overall", "N/A"),
            })

            status = "OK" if summary.get("critical_findings", 0) == 0 else "!!"
            print(
                f"  [{i}/{len(py_files)}] {status}  {rel:40s}  "
                f"score={scores.get('overall', '?'):>3}  "
                f"findings={summary.get('total_findings', 0)}"
            )

        # ----------------------------------------------------------------
        # Phase 3 : Graph context (architecture, hubs, bridges)
        # ----------------------------------------------------------------
        print("\n[Phase 3/4] Gathering graph context ...")
        arch_overview = await call_tool("get_architecture_overview_tool", {"repo_root": project_root})
        hub_nodes = await call_tool("get_hub_nodes_tool", {"repo_root": project_root})
        bridge_nodes = await call_tool("get_bridge_nodes_tool", {"repo_root": project_root})
        graph_stats = await call_tool("list_graph_stats_tool", {"repo_root": project_root})

        # --- BLAST RADIUS ANALYSIS ---
        db_path = os.path.join(project_root, ".code-review-graph", "graph.db")
        if os.path.exists(db_path):
            graph_adapter = GraphAdapter(db_path)
            for f in all_findings:
                file_rel = f.get("file")
                if not file_rel:
                    continue
                file_abs = os.path.join(project_root, file_rel)
                blast = compute_blast_radius(graph_adapter, file_abs)
                f["blast_radius"] = blast
                
                if "tags" not in f:
                    f["tags"] = []
                # Ensure the finding includes graph intelligence tags
                if isinstance(hub_nodes, str) and file_rel in hub_nodes:
                    f["tags"].append("hub-risk")
                if isinstance(bridge_nodes, str) and file_rel in bridge_nodes:
                    f["tags"].append("cross-module-risk")
                
                f["adjusted_severity"] = adjust_severity(f.get("severity", "low"), blast["total_impacted_files"])
                f["impact_score"] = compute_impact_score(f["adjusted_severity"], blast["total_impacted_files"])
                
            all_findings = sorted(all_findings, key=lambda x: x.get("impact_score", 0), reverse=True)

        # ----------------------------------------------------------------
        # Phase 4 : LLM synthesis
        # ----------------------------------------------------------------
        print("\n[Phase 4/4] Generating unified project report ...")

        # Aggregate scores
        total_lines = sum(fs["lines"] for fs in file_summaries)
        total_findings = len(all_findings)
        critical_count = sum(1 for f in all_findings if f.get("adjusted_severity", f.get("severity")) == "critical")
        high_count = sum(1 for f in all_findings if f.get("adjusted_severity", f.get("severity")) == "high")

        # Group findings by severity for the prompt
        severity_groups: dict[str, list] = {}
        for f in all_findings:
            sev = f.get("adjusted_severity", f.get("severity", "unknown"))
            severity_groups.setdefault(sev, []).append(f)

        # Build a concise summary for the LLM (to stay within token limits)
        critical_high = [f for f in all_findings if f.get("adjusted_severity", f.get("severity")) in ("critical", "high")]
        findings_for_prompt = json.dumps(critical_high[:40], indent=2)  # cap at 40

        file_table = "\n".join(
            f"  {fs['file']:40s} score={fs['score']:>3}  "
            f"findings={fs['total']}  critical={fs['critical']}  high={fs['high']}"
            for fs in file_summaries
        )

        synthesis_prompt = f"""You are a senior staff engineer performing a comprehensive code review.

## PROJECT OVERVIEW
- Root: {project_root}
- Files analyzed: {len(py_files)}
- Total lines: {total_lines}
- Total findings: {total_findings} (critical={critical_count}, high={high_count})

## FILE-BY-FILE SCORES
{file_table}

## GRAPH ARCHITECTURE OVERVIEW
{arch_overview}

## HUB NODES (most connected)
{hub_nodes}

## BRIDGE NODES (connect separate modules)
{bridge_nodes}

## GRAPH STATS
{graph_stats}

## BLAST RADIUS ANALYSIS

For each critical/high finding:
- Number of impacted files
- Top impacted files
- Whether it is a hub node
- Whether it is a bridge node
- System-level risk explanation

## CRITICAL & HIGH FINDINGS (JSON)
{findings_for_prompt}

---

Using ALL of the above data, produce a **comprehensive project review report** with:

1. **Executive Summary** - overall health, quality score, key themes.
2. **Critical Security Vulnerabilities** - file, line, explanation, fix.
3. **Performance & Algorithmic Concerns** - Big-O issues, memory leaks.
4. **Architectural Observations** - based on the graph (hubs, bridges, coupling).
5. **Top Recommendations** - prioritised action items for the team.
6. **File-Level Scorecard** - table of all files with their scores.

Be precise. Reference exact file paths and line numbers. Do NOT hallucinate findings.
"""

        llm = ChatOpenAI(
            model="Qwen/Qwen2.5-7B-Instruct",
            temperature=0,
            api_key=hf_api_key,
            base_url="https://router.huggingface.co/v1",
        )

        # Direct LLM call (no agent needed - all data is already gathered)
        result = await llm.ainvoke([HumanMessage(content=synthesis_prompt)])

        print("\n" + "=" * 70)
        print("  FULL PROJECT REVIEW REPORT")
        print("=" * 70 + "\n")
        print(result.content)

        # Save report to file
        report_path = os.path.join(project_root, "CODE_REVIEW_REPORT.md")
        with open(report_path, "w", encoding="utf-8") as fh:
            fh.write("# AI Code Review Report\n\n")
            fh.write(f"**Project:** `{project_root}`\n")
            fh.write(f"**Files:** {len(py_files)} | **Lines:** {total_lines}\n")
            fh.write(f"**Findings:** {total_findings} ")
            fh.write(f"(Critical: {critical_count}, High: {high_count})\n\n")
            fh.write("---\n\n")
            fh.write(result.content)
        print(f"\nReport saved to: {report_path}")


# ---------------------------------------------------------------------------
# Agentic Project Scan
# ---------------------------------------------------------------------------

async def agentic_project_scan(project_root: str, hf_api_key: str):
    from typing import TypedDict, List
    from langgraph.graph import StateGraph, START, END
    from langchain_community.document_loaders import TextLoader
    from langchain_text_splitters import RecursiveCharacterTextSplitter, Language
    from langchain_core.messages import HumanMessage
    from blast_radius import get_system_impact_context

    print("=" * 70)
    print("  AI CODE REVIEW - MULTI-AGENT LANGGRAPH WORKFLOW")
    print("=" * 70)
    print(f"  Project root : {project_root}")
    print("=" * 70)

    llm = ChatOpenAI(
        model="Qwen/Qwen2.5-7B-Instruct",
        temperature=0.1,
        api_key=hf_api_key,
        base_url="https://router.huggingface.co/v1",
    )

    class ReviewState(TypedDict):
        project_root: str
        chunks: List[str]
        linter_outputs: str
        impact_context: str
        bug_report: str
        performance_report: str
        security_report: str
        style_report: str
        final_report: str

    def load_and_chunk(state: ReviewState):
        print("  [Agent] Loading and chunking documents via LangChain...")
        py_files = discover_python_files(state["project_root"])
        splitter = RecursiveCharacterTextSplitter.from_language(
            language=Language.PYTHON, chunk_size=3000, chunk_overlap=300
        )
        chunks = []
        for f in py_files:
            try:
                loader = TextLoader(f, encoding="utf-8")
                docs = loader.load()
                split_docs = splitter.split_documents(docs)
                for i, d in enumerate(split_docs):
                    chunks.append(f"File: {f} (Part {i+1})\n{d.page_content}")
            except Exception:
                pass
        
        # Limit chunks to avoid context window explosion on large repositories
        if len(chunks) > 10:
            print(f"  [Agent] Warning: {len(chunks)} chunks found. Limiting to first 10 for demonstration.")
            chunks = chunks[:10]
            
        return {"chunks": chunks}

    async def _analyze_chunks(role_prompt: str, chunks: List[str], linter_data: str, impact_data: str) -> str:
        combined = "\n\n---\n\n".join(chunks)
        prompt = f"""{role_prompt}

Analyze the following code logic. Use chain-of-thought prompting to reason through the code logic, and output your findings with line-level comments. 
For ANY issue you find, you MUST provide explicit fix suggestions using code snippets and diffs.
You must output a **Confidence Score (0-100%)** for every issue.

--- SYSTEM IMPACT CONTEXT ---
{impact_data}

--- STATIC LINTER OUTPUTS ---
{linter_data}

--- CODE CONTEXT ---
{combined}
"""
        res = await llm.ainvoke([HumanMessage(content=prompt)])
        return res.content

    async def bug_agent(state: ReviewState):
        print("  [Agent] Running Bug Detection Agent...")
        report = await _analyze_chunks("You are an expert Bug Detection Agent. Your sole focus is to find logical flaws, syntax errors, edge cases, and runtime bugs.", state["chunks"], state["linter_outputs"], state["impact_context"])
        return {"bug_report": report}

    async def performance_agent(state: ReviewState):
        print("  [Agent] Running Performance Optimization Agent...")
        report = await _analyze_chunks("You are an expert Performance Optimization Agent. Your sole focus is to identify algorithmic inefficiencies, slow loops, memory leaks, and suggest optimizations.", state["chunks"], state["linter_outputs"], state["impact_context"])
        return {"performance_report": report}

    async def security_agent(state: ReviewState):
        print("  [Agent] Running Security Audit Agent...")
        report = await _analyze_chunks("You are an expert Security Audit Agent. Your sole focus is to identify security vulnerabilities like injections, hardcoded secrets, dangerous evaluations, and weak cryptography.", state["chunks"], state["linter_outputs"], state["impact_context"])
        return {"security_report": report}

    async def style_agent(state: ReviewState):
        print("  [Agent] Running Code Style Agent...")
        report = await _analyze_chunks("You are an expert Code Style Agent. Your sole focus is to review PEP-8 compliance, naming conventions, docstrings, and overall code readability.", state["chunks"], state["linter_outputs"], state["impact_context"])
        return {"style_report": report}

    async def aggregator_agent(state: ReviewState):
        print("  [Agent] Running Aggregator Agent...")
        prompt = f"""You are the Lead Code Reviewer. Aggregate the findings from your sub-agents into a final, structured code review report. 
Include an overall code quality score out of 100, and list all identified bugs, security issues, optimization suggestions, and style comments with line-level details.
CRITICAL: You MUST include explicit fix suggestions with Python code snippets for every finding you include in the report.

Bug Report:
{state['bug_report']}

Security Report:
{state['security_report']}

Performance Report:
{state['performance_report']}

Style Report:
{state['style_report']}
"""
        res = await llm.ainvoke([HumanMessage(content=prompt)])
        return {"final_report": res.content}

    # --- EXECUTION FLOW ---
    from core_scanner import run_linters_on_project

    print("  [Phase 1] Static Analysis...")
    linter_data = run_linters_on_project(project_root)

    print("  [Phase 2] Blast Radius Calculation...")
    py_files = discover_python_files(project_root)
    impact_data = get_system_impact_context(project_root, py_files)

    # Build the sequential LangGraph pipeline
    workflow = StateGraph(ReviewState)
    workflow.add_node("load", load_and_chunk)
    workflow.add_node("bug", bug_agent)
    workflow.add_node("perf", performance_agent)
    workflow.add_node("sec", security_agent)
    workflow.add_node("style", style_agent)
    workflow.add_node("agg", aggregator_agent)

    workflow.add_edge(START, "load")
    workflow.add_edge("load", "bug")
    workflow.add_edge("bug", "perf")
    workflow.add_edge("perf", "sec")
    workflow.add_edge("sec", "style")
    workflow.add_edge("style", "agg")
    workflow.add_edge("agg", END)

    app = workflow.compile()
    
    print("\nStarting LangGraph Multi-Agent Pipeline...\n")
    
    inputs = {
        "project_root": project_root,
        "linter_outputs": linter_data,
        "impact_context": impact_data
    }
    final_state = await app.ainvoke(inputs)

    print("\n" + "=" * 70)
    print("  FINAL AGENTIC REVIEW REPORT")
    print("=" * 70 + "\n")
    print(final_state["final_report"])

    report_path = os.path.join(project_root, "AGENTIC_CODE_REVIEW_REPORT.md")
    with open(report_path, "w", encoding="utf-8") as fh:
        fh.write("# AI Agentic Code Review Report\n\n")
        fh.write(f"**Project:** `{project_root}`\n")
        fh.write("---\n\n")
        fh.write(final_state["final_report"])
    print(f"\nAgentic Report saved to: {report_path}")

# ---------------------------------------------------------------------------

async def main():
    hf_api_key = (
        load_env_value("HF_API_KEY")
        or load_env_value("HUGGINGFACE_API_KEY")
        or load_env_value("HUGGINGFACEHUB_API_TOKEN")
    )
    if not hf_api_key:
        print("Missing Hugging Face API key in .env -- aborting.")
        return

    mode, target = parse_args()

    if mode == "scan":
        if not os.path.isdir(target):
            print(f"Error: '{target}' is not a directory.")
            return
        await full_project_scan(target, hf_api_key)
    elif mode == "agentic":
        if not os.path.isdir(target):
            print(f"Error: '{target}' is not a directory.")
            return
        await agentic_project_scan(target, hf_api_key)
    else:
        if not os.path.isfile(target):
            print(f"Error: '{target}' is not a file.")
            return
        await single_file_review(target, hf_api_key)


if __name__ == "__main__":
    asyncio.run(main())
