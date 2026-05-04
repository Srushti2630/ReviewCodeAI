import os
import sys
import glob
import json
import uuid
import subprocess
from datetime import datetime
from typing import TypedDict, List, AsyncGenerator
from langchain_community.document_loaders import TextLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter, Language
from langchain_core.messages import HumanMessage
from langchain_openai import ChatOpenAI
from langgraph.graph import StateGraph, START, END
from blast_radius import get_system_impact_context
from review_core import analyze_python_code

def discover_python_files(root_dir: str) -> List[str]:
    pattern = os.path.join(root_dir, "**", "*.py")
    files = glob.glob(pattern, recursive=True)
    return [f for f in files if "venv" not in f and ".venv" not in f and "node_modules" not in f]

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

def run_linters_on_project(project_root: str) -> str:
    """Run flake8, bandit, and pylint to gather static analysis data."""
    python_exe = sys.executable
    output = "--- STATIC ANALYSIS LINTER OUTPUTS ---\n\n"
    
    # Flake8
    try:
        proc = subprocess.run([python_exe, "-m", "flake8", project_root], capture_output=True, text=True)
        output += "FLAKE8 RESULTS:\n" + (proc.stdout if proc.stdout else "No issues found.") + "\n\n"
    except Exception as e:
        output += f"FLAKE8 ERROR: {e}\n\n"
        
    # Bandit (Security)
    try:
        proc = subprocess.run([python_exe, "-m", "bandit", "-r", project_root, "-ll", "-ii"], capture_output=True, text=True)
        output += "BANDIT SECURITY RESULTS:\n" + (proc.stdout if proc.stdout else "No security issues found.") + "\n\n"
    except Exception as e:
        output += f"BANDIT ERROR: {e}\n\n"
        
    # Pylint (Errors only for brevity)
    try:
        proc = subprocess.run([python_exe, "-m", "pylint", project_root, "-E"], capture_output=True, text=True)
        output += "PYLINT ERROR RESULTS:\n" + (proc.stdout if proc.stdout else "No critical errors found.") + "\n\n"
    except Exception as e:
        output += f"PYLINT ERROR: {e}\n\n"
        
    return output


def _build_structured_findings(project_root: str, py_files: List[str]) -> list[dict]:
    """Build deterministic line-level findings for UI rendering."""
    structured: list[dict] = []
    for abs_path in py_files:
        try:
            with open(abs_path, "r", encoding="utf-8", errors="replace") as fh:
                code = fh.read()
            if not code.strip():
                continue
            rel_path = os.path.relpath(abs_path, project_root)
            payload = analyze_python_code(code, file_path=rel_path, project_root=project_root)
            file_findings = payload.get("findings", [])
            for finding in file_findings:
                structured.append(
                    {
                        "file": rel_path,
                        "line": int(finding.get("line", 1)),
                        "category": finding.get("category", "quality"),
                        "severity": finding.get("severity", "low"),
                        "source": finding.get("source", "deterministic"),
                        "code": finding.get("code", ""),
                        "message": finding.get("message", ""),
                        "recommendation": finding.get("recommendation", ""),
                        "confidence": float(finding.get("confidence", 0.0)),
                    }
                )
        except Exception:
            continue
    return structured

async def run_agentic_scan(project_root: str, api_key: str, reports_dir: str, provider: str = "huggingface") -> AsyncGenerator[str, None]:
    yield json.dumps({"type": "log", "message": f"Initializing Agentic Scan for {project_root} using {provider}"}) + "\n"

    if provider == "gemini":
        from langchain_google_genai import ChatGoogleGenerativeAI
        llm = ChatGoogleGenerativeAI(
            model="gemini-2.5-flash",
            temperature=0.1,
            google_api_key=api_key,
        )
    else:
        # Default to Hugging Face
        llm = ChatOpenAI(
            model="Qwen/Qwen2.5-7B-Instruct",
            temperature=0.1,
            api_key=api_key,
            base_url="https://router.huggingface.co/v1",
        )

    async def _analyze_chunks(role_prompt: str, chunks: List[str], linter_data: str, impact_data: str) -> str:
        combined = "\n\n---\n\n".join(chunks)
        prompt = f"""{role_prompt}

You must cross-reference the provided Linter Outputs to validate your findings. 
For EVERY issue you identify, you MUST output a **Confidence Score (0-100%)**.
If an issue is confirmed by a linter, assign a high confidence score (90-100%).
You MUST provide explicit fix suggestions using code snippets and diffs.

--- SYSTEM IMPACT CONTEXT ---
{impact_data}

--- STATIC LINTER OUTPUTS ---
{linter_data}

--- CODE CONTEXT ---
{combined}
"""
        res = await llm.ainvoke([HumanMessage(content=prompt)])
        return res.content

    # Agent Functions
    def load_and_chunk(state: ReviewState):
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
        
        if len(chunks) > 10:
            chunks = chunks[:10]
            
        return {"chunks": chunks}

    async def bug_agent(state: ReviewState):
        report = await _analyze_chunks("You are an expert Bug Detection Agent. Your sole focus is to find logical flaws, syntax errors, edge cases, and runtime bugs. Rely on Flake8 and Pylint outputs if applicable.", state["chunks"], state["linter_outputs"], state["impact_context"])
        return {"bug_report": report}

    async def performance_agent(state: ReviewState):
        report = await _analyze_chunks("You are an expert Performance Optimization Agent. Your sole focus is to identify algorithmic inefficiencies, slow loops, memory leaks, and suggest optimizations.", state["chunks"], state["linter_outputs"], state["impact_context"])
        return {"performance_report": report}

    async def security_agent(state: ReviewState):
        report = await _analyze_chunks("You are an expert Security Audit Agent. Your sole focus is to identify security vulnerabilities like injections, hardcoded secrets, dangerous evaluations, and weak cryptography. Rely heavily on Bandit outputs.", state["chunks"], state["linter_outputs"], state["impact_context"])
        return {"security_report": report}

    async def style_agent(state: ReviewState):
        report = await _analyze_chunks("You are an expert Code Style Agent. Your sole focus is to review PEP-8 compliance, naming conventions, docstrings, and overall code readability. Rely on Flake8 outputs.", state["chunks"], state["linter_outputs"], state["impact_context"])
        return {"style_report": report}

    async def aggregator_agent(state: ReviewState):
        prompt = f"""You are the Lead Code Reviewer. Aggregate the findings from your sub-agents into a final summary. 
Include an overall code quality score out of 100, and a very brief overview of the codebase health.
Highlight the average confidence score across the issues.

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

    # Workflow Execution
    state = {"project_root": project_root, "linter_outputs": "", "impact_context": ""}
    
    yield json.dumps({"type": "log", "message": "Running static linters (Flake8, Bandit, Pylint)..."}) + "\n"
    state["linter_outputs"] = run_linters_on_project(project_root)

    yield json.dumps({"type": "log", "message": "Calculating system-wide impact (Blast Radius)..."}) + "\n"
    py_files = discover_python_files(project_root)
    state["impact_context"] = get_system_impact_context(project_root, py_files)

    yield json.dumps({"type": "log", "message": "Building deterministic file-level findings for editor annotations..."}) + "\n"
    structured_findings = _build_structured_findings(project_root, py_files)

    yield json.dumps({"type": "log", "message": "Loading and chunking codebase..."}) + "\n"
    state.update(load_and_chunk(state))

    yield json.dumps({"type": "log", "message": f"Created {len(state['chunks'])} chunks. Running Bug Agent..."}) + "\n"
    state.update(await bug_agent(state))
    yield json.dumps({"type": "aspect", "name": "Bug Report", "content": state["bug_report"]}) + "\n"

    yield json.dumps({"type": "log", "message": "Running Performance Agent..."}) + "\n"
    state.update(await performance_agent(state))
    yield json.dumps({"type": "aspect", "name": "Performance", "content": state["performance_report"]}) + "\n"

    yield json.dumps({"type": "log", "message": "Running Security Agent..."}) + "\n"
    state.update(await security_agent(state))
    yield json.dumps({"type": "aspect", "name": "Security", "content": state["security_report"]}) + "\n"

    yield json.dumps({"type": "log", "message": "Running Style Agent..."}) + "\n"
    state.update(await style_agent(state))
    yield json.dumps({"type": "aspect", "name": "Style", "content": state["style_report"]}) + "\n"

    yield json.dumps({"type": "log", "message": "Aggregating Final Report..."}) + "\n"
    state.update(await aggregator_agent(state))
    yield json.dumps({"type": "aspect", "name": "Summary", "content": state["final_report"]}) + "\n"


    # Save to pool
    if not os.path.exists(reports_dir):
        os.makedirs(reports_dir)
        
    report_id = datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + str(uuid.uuid4())[:8]
    report_data = {
        "id": report_id,
        "project": project_root,
        "timestamp": datetime.now().isoformat(),
        "aspects": {
            "Summary": state.get("final_report", ""),
            "Bug Report": state.get("bug_report", ""),
            "Performance": state.get("performance_report", ""),
            "Security": state.get("security_report", ""),
            "Style": state.get("style_report", "")
        },
        "structured_findings": structured_findings,
    }
    
    report_path = os.path.join(reports_dir, f"{report_id}.json")
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(report_data, f, indent=4)
        
    yield json.dumps({"type": "log", "message": f"Scan Complete! Report saved to pool as {report_id}"}) + "\n"
    yield json.dumps({"type": "complete", "report_id": report_id}) + "\n"
