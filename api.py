import os
import sys
import subprocess
import glob
import json
from fastapi import FastAPI, BackgroundTasks, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse
from pydantic import BaseModel
import asyncio
from urllib.parse import urlparse
import logging
from core_scanner import run_agentic_scan
import pathlib

class SaveRequest(BaseModel):
    file_path: str
    content: str

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(title="GenAI Code Review API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

PROJECT_ROOT = os.path.abspath(os.path.dirname(__file__))
REPORTS_DIR = os.path.join(PROJECT_ROOT, "reports_pool")
PROJECTS_DIR = os.path.join(PROJECT_ROOT, "projects")
os.makedirs(REPORTS_DIR, exist_ok=True)
os.makedirs(PROJECTS_DIR, exist_ok=True)

CURRENT_SCAN_DIR = PROJECT_ROOT


def _resolve_scan_dir(target_dir: str) -> str:
    """Resolve requested scan directory safely.

    - GitHub URLs are handled by /api/init, so stream should use CURRENT_SCAN_DIR.
    - Non-existent paths fall back to CURRENT_SCAN_DIR to avoid invalid cwd errors.
    """
    candidate = (target_dir or ".").strip()
    if not candidate or candidate == ".":
        return CURRENT_SCAN_DIR
    if candidate.startswith("http://") or candidate.startswith("https://"):
        return CURRENT_SCAN_DIR
    resolved = os.path.abspath(candidate)
    if not os.path.isdir(resolved):
        return CURRENT_SCAN_DIR
    return resolved

class InitRequest(BaseModel):
    target_dir: str

class ScanRequest(BaseModel):
    mode: str = "agentic" # "scan" or "agentic"
    target_dir: str = "."

@app.get("/")
async def serve_frontend():
    index_path = os.path.join(PROJECT_ROOT, "index.html")
    if os.path.exists(index_path):
        return FileResponse(index_path)
    return HTMLResponse("<h1>Dashboard not found</h1>", status_code=404)


@app.get("/favicon.ico")
async def favicon():
    # Avoid noisy 404s when no favicon is present.
    return HTMLResponse(status_code=204, content="")

@app.post("/api/init")
async def init_project(request: InitRequest):
    global CURRENT_SCAN_DIR
    target = request.target_dir.strip()
    
    if target.startswith("http://") or target.startswith("https://"):
        repo_name = urlparse(target).path.strip("/").split("/")[-1].replace(".git", "")
        repo_path = os.path.join(PROJECTS_DIR, repo_name)
        if not os.path.exists(repo_path):
            logger.info(f"Cloning {target} into {repo_path}")
            proc = subprocess.run(["git", "clone", target, repo_path], capture_output=True, text=True)
            if proc.returncode != 0:
                raise HTTPException(status_code=500, detail=f"Git clone failed: {proc.stderr}")
        CURRENT_SCAN_DIR = repo_path
        return {"message": f"Cloned and set root to {CURRENT_SCAN_DIR}"}
    else:
        CURRENT_SCAN_DIR = os.path.abspath(target)
        return {"message": f"Project root set to {CURRENT_SCAN_DIR}"}

@app.get("/api/scan/stream")
async def stream_scan(target_dir: str = ".", api_key: str = None, provider: str = "huggingface"):
    scan_dir = _resolve_scan_dir(target_dir)
        
    final_key = api_key
    if not final_key:
        # Fallback to server-side .env
        final_key = os.environ.get("HF_API_KEY" if provider == "huggingface" else "GEMINI_API_KEY", "")
        if not final_key:
            from dotenv import load_dotenv
            load_dotenv(os.path.join(PROJECT_ROOT, ".env"))
            final_key = os.environ.get("HF_API_KEY" if provider == "huggingface" else "GEMINI_API_KEY", "")
            
    if not final_key:
        # Yield an error log if no key is found
        async def error_gen():
            yield json.dumps({"type": "log", "message": f"ERROR: No API key found for {provider}. Please provide one in the UI or .env file."}) + "\n"
        return StreamingResponse(error_gen(), media_type="text/event-stream")
        
    return StreamingResponse(run_agentic_scan(scan_dir, final_key, REPORTS_DIR, provider), media_type="text/event-stream")

@app.get("/api/reports")
async def list_reports():
    reports = []
    for f in glob.glob(os.path.join(REPORTS_DIR, "*.json")):
        with open(f, "r", encoding="utf-8") as file:
            try:
                data = json.load(file)
                reports.append({
                    "id": data.get("id"),
                    "project": data.get("project"),
                    "timestamp": data.get("timestamp")
                })
            except:
                pass
    reports.sort(key=lambda x: x["timestamp"], reverse=True)
    return {"reports": reports}

@app.get("/api/reports/{report_id}")
async def get_report_by_id(report_id: str):
    path = os.path.join(REPORTS_DIR, f"{report_id}.json")
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    raise HTTPException(status_code=404, detail="Report not found")

@app.post("/api/scan")
async def start_scan(request: ScanRequest, background_tasks: BackgroundTasks):
    global CURRENT_SCAN_DIR
    # Keep legacy fast scan support
    def run_scan():
        python_exe = sys.executable
        cmd = [python_exe, "client.py", f"--{request.mode}", CURRENT_SCAN_DIR]
        subprocess.run(cmd, cwd=PROJECT_ROOT)
    
    background_tasks.add_task(run_scan)
    return {"message": f"Legacy scan started in background for: {CURRENT_SCAN_DIR}"}

@app.get("/api/report")
async def get_report():
    # Legacy endpoint for fallback
    report_path = os.path.join(CURRENT_SCAN_DIR, "AGENTIC_CODE_REVIEW_REPORT.md")
    if os.path.exists(report_path):
        with open(report_path, "r", encoding="utf-8") as f:
            return {"report": f.read()}
    return {"report": f"No legacy report found."}

@app.post("/api/graph/build")
async def build_graph(background_tasks: BackgroundTasks):
    def run_build():
        python_exe = sys.executable
        subprocess.run([python_exe, "-m", "code_review_graph", "build", "--repo", CURRENT_SCAN_DIR], cwd=CURRENT_SCAN_DIR)
        subprocess.run([python_exe, "-m", "code_review_graph", "visualize", "--repo", CURRENT_SCAN_DIR], cwd=CURRENT_SCAN_DIR)
    
    background_tasks.add_task(run_build)
    return {"message": "Graph build started in background. Refresh map in a minute."}

@app.get("/api/init_status")
async def get_init_status():
    return {"current_dir": CURRENT_SCAN_DIR}

@app.get("/api/graph")
async def get_graph():
    graph_dir = os.path.join(CURRENT_SCAN_DIR, ".code-review-graph")
    graph_path = os.path.join(graph_dir, "graph.html")
    
    if not os.path.exists(graph_path):
        if os.path.exists(graph_dir):
            html_files = [f for f in os.listdir(graph_dir) if f.endswith(".html")]
            if html_files:
                return FileResponse(os.path.join(graph_dir, html_files[0]))
        if not os.path.isdir(CURRENT_SCAN_DIR):
            raise HTTPException(status_code=400, detail=f"Current scan directory is invalid: {CURRENT_SCAN_DIR}")
        python_exe = sys.executable
        proc = subprocess.run([python_exe, "-m", "code_review_graph", "visualize", "--repo", CURRENT_SCAN_DIR], cwd=CURRENT_SCAN_DIR, capture_output=True, text=True)
        if os.path.exists(graph_path):
            return FileResponse(graph_path)
    
    if os.path.exists(graph_path):
        return FileResponse(graph_path)
        
    raise HTTPException(status_code=404, detail=f"Graph visualization not found in {CURRENT_SCAN_DIR}")

@app.get("/api/files")
async def list_project_files():
    """Returns a nested structure of files and folders in the current project."""
    if not CURRENT_SCAN_DIR or not os.path.exists(CURRENT_SCAN_DIR):
        return {"files": []}
    
    def get_dir_tree(path):
        tree = []
        try:
            for entry in os.scandir(path):
                if entry.name.startswith(('.', '__pycache__', 'node_modules', 'venv', '.venv')):
                    continue
                if entry.is_dir():
                    tree.append({
                        "name": entry.name,
                        "type": "directory",
                        "children": get_dir_tree(entry.path)
                    })
                else:
                    tree.append({
                        "name": entry.name,
                        "type": "file",
                        "path": os.path.relpath(entry.path, CURRENT_SCAN_DIR)
                    })
        except Exception:
            pass
        return sorted(tree, key=lambda x: (x["type"] == "file", x["name"]))

    return {"files": get_dir_tree(CURRENT_SCAN_DIR)}

@app.get("/api/file/content")
async def get_file_content(path: str):
    """Returns the content of a specific file."""
    full_path = os.path.join(CURRENT_SCAN_DIR, path)
    if not os.path.exists(full_path) or not os.path.isfile(full_path):
        raise HTTPException(status_code=404, detail="File not found")
    
    try:
        with open(full_path, "r", encoding="utf-8") as f:
            return {"content": f.read()}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/file/save")
async def save_file_content(request: SaveRequest):
    """Saves updated content to a file."""
    full_path = os.path.join(CURRENT_SCAN_DIR, request.file_path)
    if not os.path.exists(full_path):
        raise HTTPException(status_code=404, detail="File not found")
    
    try:
        with open(full_path, "w", encoding="utf-8") as f:
            f.write(request.content)
        return {"message": "File saved successfully"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
