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
