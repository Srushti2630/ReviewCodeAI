# NeuroGraph AI Technical Documentation

## Overview
NeuroGraph AI is a distributed code review system that utilizes the Model Context Protocol (MCP), LangGraph, and a multi-agent architectural pattern to perform deep repository analysis.

## System Components

### 1. Backend Infrastructure (`api.py`)
- **Framework**: FastAPI
- **Concurrency**: Asynchronous event loop with `BackgroundTasks` for long-running builds.
- **Streaming**: Implements raw HTTP streaming for real-time log and report delivery.
- **Project Management**: 
    - `/api/init`: Clones external repositories into `./projects/`.
    - `/api/graph/build`: Triggers the persistent knowledge graph creation.

### 2. Analysis Engine (`core_scanner.py`)
- **Multi-Agent Workflow**:
    - **Load & Chunk**: Recursively discovers Python files and splits them into semantically coherent blocks (3000 chars) using `RecursiveCharacterTextSplitter`.
    - **Linter Engine**: Executes `flake8`, `bandit`, and `pylint` in a subprocess. The stdout is captured and injected into the LLM context.
    - **Blast Radius Analysis**:
        - **Deterministic Mode**: Computes transitive dependencies (upstream/downstream) for every finding, reweights severity, and calculates a log-based impact score.
        - **Agentic Mode**: Injects a "System Impact Context" into every agent's prompt, allowing AI models to reason about the global consequences of local code changes.
    - **AI Agents**: Four specialized agents (Bug, Perf, Security, Style) invoke the LLM (Qwen 2.5 7B) with specialized system prompts.
    - **Aggregator**: Compiles sub-agent outputs into a summary JSON structure.
- **Scoring Logic**: Agents are instructed to provide a Confidence Score (0-100%) for each finding by comparing their internal reasoning with linter data.

### 3. Frontend Dashboard (`index.html`)
- **Aesthetics**: Glassmorphism dark theme with blur effects and responsive grid.
- **State Management**:
    - **Step 1**: Initialization.
    - **Step 2**: Unlocking analysis tools once the graph is mapped.
- **Real-time Feedback**: Consumes the streaming JSON from `/api/scan/stream` to update the "Live Terminal" and populate report tabs on-the-fly.

### 4. Graph Architecture (`code-review-graph`)
- **Backend**: Tree-sitter powered AST analysis.
- **Storage**: SQLite database and HTML visualization stored in the target project's `.code-review-graph/` directory.

## Data Flow
1. **Request**: User provides a URL/Path.
2. **Init**: Files are localized.
3. **Graph**: Structural mapping occurs.
4. **Scan**: 
    - Linters generate deterministic data.
    - Chunks + Linter data are sent to LLM Agents.
    - Agents stream JSON results back to UI.
5. **Storage**: Final result is pushed to `./reports_pool/`.

## Environment Variables
- `HF_API_KEY`: Required for LLM inference.
- `VIRTUAL_ENV`: (Optional) Path to the python venv.

## Troubleshooting
- **404 on Graph**: Ensure the `--repo` flag is used in `api.py` to match the target directory.
- **Timeout**: The graph build for very large repos (>1000 files) may take several minutes; increase polling limit in `index.html` if necessary.

---

## Detailed Architecture (Full System)

This section documents the complete runtime architecture, including FastAPI orchestration, MCP internals, deterministic analyzers, multi-agent orchestration, graph impact analysis, and frontend data binding.

### Runtime Building Blocks

1. **Frontend (`index.html`)**
   - Single-page UI with:
     - Target initialization panel
     - Provider/API key configuration
     - Scan trigger and stream consumer
     - Live terminal logs
     - Aspect tabs (`Summary`, `Bug Report`, `Performance`, `Security`, `Style`)
     - Review workspace:
       - File tree from `/api/files`
       - Editor content from `/api/file/content`
       - Line-level highlights from `structured_findings`
       - Issue cards with severity/category/confidence/recommendation
     - Graph view iframe loading `/api/graph`
     - Report pool modal loading `/api/reports` and `/api/reports/{id}`

2. **Web API (`api.py`)**
   - `GET /` serves dashboard.
   - `POST /api/init` sets active project:
     - local path or cloned GitHub repo under `projects/`.
   - `POST /api/graph/build` runs:
     - `python -m code_review_graph build --repo CURRENT_SCAN_DIR`
     - `python -m code_review_graph visualize --repo CURRENT_SCAN_DIR`
   - `GET /api/graph` serves generated graph HTML (or attempts generation).
   - `GET /api/scan/stream` streams JSON events from `run_agentic_scan(...)`.
   - `GET /api/reports` and `GET /api/reports/{id}` for persisted scan history.
   - `GET /api/files`, `GET /api/file/content`, `POST /api/file/save` for project browsing/editing.
   - `GET /favicon.ico` returns 204 to suppress browser 404 noise.

3. **Agentic Scan Engine (`core_scanner.py`)**
   - Discovers Python files.
   - Runs static analyzers:
     - `flake8`, `bandit`, `pylint -E`
   - Computes system impact context (`blast_radius.get_system_impact_context`).
   - Chunks source with LangChain recursive splitter (Python mode, size 3000/overlap 300).
   - Runs specialized agent prompts against selected model provider:
     - Bug, Performance, Security, Style
   - Runs aggregator prompt to produce final unified summary.
   - Builds deterministic file/line findings (`review_core.analyze_python_code`) for editor annotations.
   - Persists report JSON in `reports_pool/`.

4. **Deterministic Analyzer (`review_core.py`)**
   - Runs Pylint in JSON mode against temp file.
   - Parses AST metrics and custom issue heuristics:
     - security: `eval/exec`, `shell=True`, bare except
     - bug: division by zero literal, mutable defaults
     - performance: append loops (comprehension hint)
     - quality: high complexity threshold
   - Produces:
     - `summary`, `scores`, `metrics`, `findings`, markdown `report`
   - Severity penalties roll into weighted overall score.

5. **Graph Impact Module (`blast_radius.py`)**
   - Reads `.code-review-graph/graph.db` using SQLite.
   - Traverses inbound/outbound dependency edges (bounded depth BFS).
   - Computes:
     - impacted file set
     - severity escalation based on blast size
     - impact score (`severity_weight * log(blast_size + 2)`)
   - Produces context injected into LLM prompts.

6. **MCP Tooling Layer (`main.py` + `client.py`)**
   - `main.py` launches FastMCP tool server exposing tools:
     - `add`
     - `pylintcheck`
     - `pythonreview` (bridges to `review_core.analyze_python_code_json`)
     - `cpplinter` (libclang-based C++ diagnostics)
   - `client.py` (CLI mode) starts MCP sessions via `MultiServerMCPClient`:
     - session 1: local `main.py` MCP server (`demo_server`)
     - session 2: `code_review_graph serve`
   - Loads tool manifests and invokes tools directly and/or through agent prompts.

### Persistent Data

- `reports_pool/*.json`:
  - `id`, `project`, `timestamp`
  - `aspects` (summary + specialist reports)
  - `structured_findings` (for editor highlighting)
- `projects/<repo>`:
  - cloned target repositories
- `<target>/.code-review-graph/`:
  - `graph.db`
  - visualization HTML artifact(s)

---

## Mermaid: End-to-End System Architecture

```mermaid
flowchart LR
    U[User Browser] --> FE[index.html SPA]
    FE -->|REST + SSE| API[FastAPI api.py]

    subgraph Backend
        API --> INIT[/api/init/]
        API --> STREAM[/api/scan/stream/]
        API --> GRAPHB[/api/graph/build/]
        API --> GRAPH[/api/graph/]
        API --> REPORTS[/api/reports + /api/reports/:id/]
        API --> FILES[/api/files + /api/file/content + /api/file/save/]

        STREAM --> CS[core_scanner.run_agentic_scan]
        CS --> LINT[Flake8 + Bandit + Pylint]
        CS --> BR[blast_radius.get_system_impact_context]
        CS --> CHUNK[LangChain Recursive splitter]
        CS --> BUG[Bug Agent Prompt]
        CS --> PERF[Performance Agent Prompt]
        CS --> SEC[Security Agent Prompt]
        CS --> STYLE[Style Agent Prompt]
        CS --> AGG[Aggregator Prompt]
        CS --> DET[Deterministic findings via review_core.analyze_python_code]
        CS --> STORE[(reports_pool/*.json)]

        GRAPHB --> CRG[code_review_graph build + visualize]
        GRAPH --> CRG
        CRG --> GDB[(.code-review-graph/graph.db)]
        CRG --> GHTML[(.code-review-graph/graph.html)]

        BR --> GDB
        DET --> RC[review_core.py]
        RC --> PYLINTJSON[Pylint JSON + AST rules]
    end

    FE -->|Report Pool Load| REPORTS
    FE -->|File Explorer| FILES
    FE -->|Graph iframe| GRAPH
    STORE --> REPORTS
    GHTML --> GRAPH
```

---

## Mermaid: Agentic Streaming Sequence (Web Path)

```mermaid
sequenceDiagram
    participant User
    participant FE as Frontend (index.html)
    participant API as FastAPI (api.py)
    participant CS as core_scanner.py
    participant LLM as HF/Gemini Model
    participant BR as blast_radius.py
    participant RC as review_core.py
    participant FS as reports_pool

    User->>FE: Enter path/URL, click Initialize
    FE->>API: POST /api/init
    API-->>FE: current project set (clone if URL)
    FE->>API: POST /api/graph/build
    API-->>FE: graph build started

    User->>FE: Start Deep Scan
    FE->>API: GET /api/scan/stream
    API->>CS: run_agentic_scan(scan_dir, api_key, provider)
    CS-->>FE: {type:"log", message:"running linters"}

    CS->>CS: run_linters_on_project (flake8/bandit/pylint)
    CS->>BR: get_system_impact_context(project_root, py_files)
    BR->>BR: query graph.db + compute blast radius context
    BR-->>CS: impact context text

    CS->>CS: load_and_chunk Python files
    CS->>LLM: Bug agent prompt + chunks + linter + impact
    LLM-->>CS: bug report
    CS-->>FE: {type:"aspect", name:"Bug Report", content:...}

    CS->>LLM: Performance prompt
    LLM-->>CS: performance report
    CS-->>FE: {type:"aspect", name:"Performance", content:...}

    CS->>LLM: Security prompt
    LLM-->>CS: security report
    CS-->>FE: {type:"aspect", name:"Security", content:...}

    CS->>LLM: Style prompt
    LLM-->>CS: style report
    CS-->>FE: {type:"aspect", name:"Style", content:...}

    CS->>LLM: Aggregator prompt with all aspect outputs
    LLM-->>CS: final summary
    CS-->>FE: {type:"aspect", name:"Summary", content:...}

    CS->>RC: analyze_python_code for each file
    RC-->>CS: structured findings per file/line
    CS->>FS: write report JSON (aspects + structured_findings)
    CS-->>FE: {type:"complete", report_id:...}

    FE->>API: GET /api/reports/{id}
    API-->>FE: report payload
    FE->>API: GET /api/files + /api/file/content
    API-->>FE: file tree + code content
    FE->>FE: render highlights + issue cards
```

---

## Mermaid: MCP Internal Workings (CLI Path)

```mermaid
flowchart TD
    CLI[client.py] --> ARGS[parse_args]
    ARGS --> MODE1[single_file_review]
    ARGS --> MODE2[full_project_scan]
    ARGS --> MODE3[agentic_project_scan]

    subgraph MCP_Orchestration
        CFG[build_server_config] --> MSS[MultiServerMCPClient]
        MSS --> S1[Session: demo_server<br/>python main.py]
        MSS --> S2[Session: code_review_graph serve]
        S1 --> TOOLS1[load_mcp_tools]
        S2 --> TOOLS2[load_mcp_tools]
        TOOLS1 --> ALLTOOLS[tool_map]
        TOOLS2 --> ALLTOOLS
    end

    MODE1 --> CFG
    MODE2 --> CFG

    subgraph FastMCP_Server_main_py
        MCP[FastMCP instance]
        MCP --> TADD[tool add]
        MCP --> TPYL[pylintcheck]
        MCP --> TPYR[pythonreview]
        MCP --> TCPP[cpplinter]
        TPYR --> RC2[review_core.analyze_python_code_json]
        TCPP --> CLANG[libclang/cindex]
    end

    MODE1 --> AGENT1[create_react_agent + LLM]
    AGENT1 --> CALL1[Calls MCP tools incl pythonreview + graph tools]
    CALL1 --> ALLTOOLS

    MODE2 --> DETSCAN[Deterministic per-file pythonreview calls]
    DETSCAN --> BR2[blast radius + adjusted severity + impact score]
    BR2 --> SYNTH[Single synthesis LLM call for project report]
    SYNTH --> OUT1[CODE_REVIEW_REPORT.md]

    MODE3 --> LG[LangGraph sequential nodes]
    LG --> OUT2[AGENTIC_CODE_REVIEW_REPORT.md]
```

---

## Mermaid: Internal Agent Pipeline (LangGraph-style)

```mermaid
flowchart LR
    START([START]) --> LOAD[load_and_chunk]
    LOAD --> BUG[bug_agent]
    BUG --> PERF[performance_agent]
    PERF --> SEC[security_agent]
    SEC --> STYLE[style_agent]
    STYLE --> AGG[aggregator_agent]
    AGG --> END([END])

    LINTDATA[(linter_outputs)] --> BUG
    LINTDATA --> PERF
    LINTDATA --> SEC
    LINTDATA --> STYLE

    IMPACT[(impact_context)] --> BUG
    IMPACT --> PERF
    IMPACT --> SEC
    IMPACT --> STYLE
```

---

## API Surface (Complete)

### Primary Endpoints
- `GET /` -> serves `index.html`
- `GET /favicon.ico` -> `204`
- `POST /api/init` -> set/clone target project and update `CURRENT_SCAN_DIR`
- `GET /api/init_status` -> current active scan directory
- `GET /api/scan/stream` -> SSE-like JSON-line stream from agentic scanner
- `POST /api/graph/build` -> background build + visualize graph
- `GET /api/graph` -> serve graph HTML / attempt visualize fallback
- `GET /api/reports` -> list saved reports
- `GET /api/reports/{report_id}` -> fetch one report payload
- `GET /api/files` -> nested project tree
- `GET /api/file/content?path=...` -> file contents
- `POST /api/file/save` -> write updated file content

### Legacy Compatibility Endpoints
- `POST /api/scan` -> triggers CLI scan in background
- `GET /api/report` -> legacy markdown report file lookup

---

## Notes on Internal Safety and Reliability

- `api.py` now resolves scan target paths safely in `/api/scan/stream`:
  - URL/non-directory inputs fall back to `CURRENT_SCAN_DIR`.
- Graph route validates directory existence before spawning subprocess.
- Frontend has markdown fallback if CDN `marked` script is blocked.
- Frontend graph refresh pre-checks endpoint and degrades gracefully to blank iframe with log message.

---

## Practical Extension Points

1. **Add review workflow actions** (accept/fix/dismiss per finding):
   - Extend report schema with finding status and timestamps.
2. **Incremental scans**:
   - Diff-aware scan and cache linter/AST outputs by file hash.
3. **Multi-user sessions**:
   - Replace global `CURRENT_SCAN_DIR` with session-scoped state.
4. **Frontend modularization**:
   - Split `index.html` into componentized app for long-term maintainability.
