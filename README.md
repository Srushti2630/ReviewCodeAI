# NeuroGraph AI | Advanced Code Review Assistant

NeuroGraph AI is a next-generation code review ecosystem that combines **Multi-Agent LangGraph Workflows**, **Static Analysis Linters**, and **Graph-Based Architectural Topology**. It delivers deep-dive, deterministic reviews with streaming real-time feedback and a premium dashboard.

## 🚀 Key Features

- **🧠 Multi-Agent Deep Scan**: A LangGraph-powered pipeline featuring specialized agents for **Bug Detection**, **Security Auditing**, **Performance Optimization**, and **Code Style**.
- **🔍 Triple-Linter Validation**: Integrates `Pylint`, `Flake8`, and `Bandit` to provide a baseline of deterministic findings before AI analysis.
- **🎯 Confidence Scoring**: Every AI finding is assigned a **Confidence Score (0-100%)** based on cross-validation with linter outputs.
- **🕸️ Architecture Topology**: Real-time interactive visualization of your repository's structure using `code-review-graph`.
- **🐙 GitHub Native**: Clone and analyze public repositories by simply pasting their GitHub URL.
- **📺 Live Streaming UI**: A premium Glassmorphism dashboard with a live "Terminal" that streams agent logs and reports via Server-Sent Events (SSE).
- **📚 Reports Pool**: Centralized management of all historical scans, accessible via a dedicated library interface.

## 🏗️ Architecture

The system is built on a modular FastAPI backend and a Vanilla JS/CSS frontend:

- **`api.py`**: The central orchestrator. Manages project initialization (git clone), SSE streaming, and the reports database.
- **`core_scanner.py`**: The AI engine. Implements the LangGraph state machine, executes linters, and pipes JSON streams.
- **`index.html`**: The premium frontend dashboard. Features multi-tab reporting and interactive graph visualization.
- **`client.py`**: Legacy CLI tool for deterministic and fast terminal-based scans.

### Multi-Agent Pipeline
1. **Init**: Clones repo or sets local path.
2. **Linter Step**: Runs Flake8, Bandit, and Pylint concurrently.
3. **Chunking**: Splits codebases into semantically relevant chunks.
4. **Specialized Agents**: 
   - **Bug Agent**: Focuses on logic and syntax.
   - **Security Agent**: Focuses on vulnerabilities (vetted by Bandit).
   - **Perf Agent**: Focuses on complexity and memory.
   - **Style Agent**: Focuses on PEP-8 (vetted by Flake8).
5. **Aggregator**: Synthesizes a unified report with scoring.

## 🛠️ Setup

```bash
# 1. Clone NeuroGraph
git clone <repo-url> && cd GenAi_Code_Review

# 2. Setup Environment
python -m venv .venv
source .venv/bin/activate  # .venv\Scripts\activate on Windows
pip install -r requirements.txt
pip install flake8 bandit pylint

# 3. Configure API Keys
# Add your HF_API_KEY to a .env file
echo HF_API_KEY=your_huggingface_key > .env
```

## 🚀 Usage

### Launching the Dashboard (Recommended)
The dashboard provides the most functional and visual experience.

```bash
# Start the FastAPI server
python api.py
```
Open **[http://localhost:8000](http://localhost:8000)** in your browser.

1. **Step 01**: Enter a GitHub URL or Local Path and click **Proceed**.
2. **Step 02**: Once the graph is mapped, click **Start Deep Scan**.
3. **Tabs**: Navigate through the Summary, Bugs, Security, Performance, and Style tabs as they populate live.

### CLI Usage (Legacy)
```bash
# Fast deterministic scan
python client.py --scan D:\Path\To\Project

# Deep agentic scan
python client.py --agentic D:\Path\To\Project
```

## 📊 Reports Pool
All deep scans are stored in `./reports_pool/` as structured JSON files. You can access them anytime via the **Report Pool** button in the dashboard to reload historical findings without re-running the scan.

## ⚖️ Scoring Weights
Overall Quality Score is calculated based on:
- **Security**: 35%
- **Logic/Bugs**: 30%
- **Performance**: 20%
- **Style**: 15%
---
Built with ❤️ by Antigravity AI
