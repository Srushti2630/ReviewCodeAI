# AI Code Review Assistant

This project is a next-generation AI-driven code review assistant that integrates Generative AI, LangGraph, and the Model Context Protocol (MCP). It is designed to perform deterministic, line-level code reviews with real-time feedback and deep architectural awareness.

## Features

- **Semantic Code Parsing**: Uses AST-aware chunking to break down code into semantically meaningful units.
- **MCP Server Integration**: Decouples diagnostic tool execution through FastMCP, enabling local, native execution of linters like Pylint and Clang.
- **code-review-graph Integration**: Queries the `code-review-graph` MCP server to identify upstream callers, downstream dependent modules, and assess the "blast radius" of code changes.
- **Deterministic Scoring**: Calculates a Code Quality Score mathematically based on severity enumerations of identified issues.
- **Multi-Agent Orchestration**: Utilizes a LangGraph-powered React agent to drive the logic, synthesizing findings and automatically offering code remediations.

## Architecture

The system consists of two primary components:
1. **MCP Server (`main.py`)**: Exposes native python API tools (like `pythonreview`, `pylintcheck`, `cpplinter`) directly to the LLM. 
2. **Client Application (`client.py`)**: Uses LangChain and LangGraph to manage an agent that coordinates the LLM, the `demo_server` tools, and the `code-review-graph` MCP server.

## Prerequisites

- Python 3.9+
- A Hugging Face API Key (set as `HF_API_KEY` in your `.env` file).
- Installation of `code-review-graph` (e.g. `pip install code-review-graph`).

## Setup and Installation

1. Clone this repository.
2. Create and activate a virtual environment.
3. Install dependencies:
   ```bash
   pip install -r requirements.txt
   pip install code-review-graph
   ```
4. Configure your `.env` file:
   ```env
   HF_API_KEY=your_huggingface_api_key_here
   ```
5. Initialize `code-review-graph` in the project:
   ```bash
   code-review-graph build
   ```

## Usage

To start the code review assistant, run the client:

```bash
python client.py
```

The client will:
1. Connect to the local demo MCP server (`main.py`).
2. Connect to the `code-review-graph` MCP server.
3. Instantiate the LLM agent to review the submitted code snippet.
4. Output a comprehensive final review report detailing any critical findings, scores, and recommended patches.
