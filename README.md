# AI Code Review Assistant

An intelligent, multi-agent code review system that integrates **Generative AI**, **LangGraph**, **Model Context Protocol (MCP)**, and **code-review-graph** to deliver deterministic, line-level code reviews with deep architectural awareness.

## Features

- **Full Project Scan**: Analyzes every Python file in a project, builds a structural knowledge graph, and produces a unified review report with scores and prioritized findings.
- **Single File Review**: Interactive agent-driven review of an individual file with cross-file context.
- **Deterministic Scoring**: Computes Code Quality Scores mathematically based on severity-weighted findings (not LLM guessing).
- **code-review-graph Integration**: Uses Tree-sitter AST parsing to build a persistent knowledge graph, enabling blast-radius analysis, hub/bridge node detection, and architectural overview.
- **MCP Server Architecture**: Decouples diagnostic tools (Pylint, Clang, AST analysis) through FastMCP for native-speed execution.

## Architecture

The system operates in a **4-phase pipeline** during a full scan:

| Phase | Description | Tool |
|-------|-------------|------|
| **1. Graph Build** | Parses the project into nodes and edges using Tree-sitter | `code-review-graph` MCP |
| **2. Deterministic Review** | Runs `pythonreview` on every `.py` file (AST + Pylint analysis) | `demo_server` MCP |
| **3. Graph Context** | Fetches architecture overview, hub nodes, bridge nodes | `code-review-graph` MCP |
| **4. LLM Synthesis** | Produces a unified report from all deterministic data | LLM (Qwen) |

### Components

- **`main.py`** - FastMCP server exposing `pythonreview`, `pylintcheck`, `cpplinter` tools.
- **`client.py`** - Orchestrates the full pipeline: graph build, per-file review, context gathering, LLM synthesis.
- **`review_core.py`** - Deterministic AST and Pylint analysis engine with severity-weighted scoring.

## Prerequisites

- Python 3.10+
- A Hugging Face API Key

## Setup

```bash
# 1. Clone the repo
git clone <repo-url> && cd GenAi_Code_Review

# 2. Create virtual environment
python -m venv .venv
.venv\Scripts\activate  # Windows

# 3. Install dependencies
pip install -r requirements.txt
pip install code-review-graph

# 4. Configure API key
echo HF_API_KEY=your_key_here > .env
```

## Usage

### Full Project Scan (Recommended)

Scans every Python file in the target directory, builds the knowledge graph, and generates a comprehensive report saved as `CODE_REVIEW_REPORT.md`.

```bash
# Explicit scan mode
python client.py --scan D:\path\to\your\project

# Passing a directory also triggers full scan
python client.py D:\path\to\your\project
```

### Agentic Project Scan (Deep Dive)

Gives control over to an AI agent to freely explore the repository, identify hubs, test for specific bugs, and generate an independent report saved as `AGENTIC_CODE_REVIEW_REPORT.md`.

```bash
python client.py --agentic D:\path\to\your\project
```

### Single File Review

Interactive agent-driven review of one file.

```bash
python client.py D:\path\to\your\project\main.py
```

### Interactive Mode

```bash
python client.py
# Prompts: "Enter the file or directory path to review:"
```

## Output

The full scan produces:
- **Terminal output** with per-file scores and a progress indicator.
- **`CODE_REVIEW_REPORT.md`** saved in the project root containing:
  - Executive Summary with overall quality score
  - Critical Security Vulnerabilities
  - Performance & Algorithmic Concerns
  - Architectural Observations (from the knowledge graph)
  - Top Recommendations
  - File-Level Scorecard

## Scoring

Scores are computed **deterministically** using severity weights:

| Severity | Weight |
|----------|--------|
| Critical | 35 |
| High | 20 |
| Medium | 10 |
| Low | 4 |

Category scores (Security, Performance, Quality, Style) are weighted into an overall score:
- Security: 35%
- Quality: 30%
- Performance: 20%
- Style: 15%
