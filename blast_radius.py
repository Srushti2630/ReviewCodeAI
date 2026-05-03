import sqlite3
import math
import os
from collections import deque

class GraphAdapter:
    def __init__(self, db_path):
        self.db_path = db_path
        self._conn = None

    @property
    def conn(self):
        if self._conn is None:
            self._conn = sqlite3.connect(self.db_path)
        return self._conn

    def get_outgoing(self, file_node: str):
        cursor = self.conn.cursor()
        cursor.execute('''
            SELECT DISTINCT n.file_path
            FROM edges e
            JOIN nodes n ON e.target_qualified = n.qualified_name
            WHERE e.file_path = ? AND n.file_path != ?
        ''', (file_node, file_node))
        return [row[0] for row in cursor.fetchall()]

    def get_incoming(self, file_node: str):
        cursor = self.conn.cursor()
        cursor.execute('''
            SELECT DISTINCT e.file_path
            FROM edges e
            JOIN nodes n ON e.target_qualified = n.qualified_name
            WHERE n.file_path = ? AND e.file_path != ?
        ''', (file_node, file_node))
        return [row[0] for row in cursor.fetchall()]

def compute_blast_radius(graph: GraphAdapter, file_node: str, depth: int = 3) -> dict:
    visited = set()
    queue = deque([(file_node, 0)])
    impacted_files = set()
    
    while queue:
        current_node, current_depth = queue.popleft()
        if current_node in visited:
            continue
        visited.add(current_node)
        if current_node != file_node:
            impacted_files.add(current_node)
            
        if current_depth < depth:
            for out_node in graph.get_outgoing(current_node):
                if out_node not in visited:
                    queue.append((out_node, current_depth + 1))
            for in_node in graph.get_incoming(current_node):
                if in_node not in visited:
                    queue.append((in_node, current_depth + 1))
                    
    return {
        "total_impacted_files": len(impacted_files),
        "impacted_files": list(impacted_files),
        "depth": depth
    }

def adjust_severity(base_severity: str, blast_size: int) -> str:
    base = base_severity.lower()
    if blast_size > 10:
        return "critical"
    if blast_size > 5:
        if base in ("medium", "low"):
            return "high"
        return base
    if blast_size > 2:
        if base == "low":
            return "medium"
        return base
    return base

def compute_impact_score(severity: str, blast_size: int) -> float:
    weights = {"critical": 5.0, "high": 4.0, "medium": 3.0, "low": 2.0}
    weight = weights.get(severity.lower(), 1.0)
    return weight * math.log(blast_size + 2)

def get_system_impact_context(project_root: str, files: list[str]) -> str:
    """Gather impact context for a list of files to help LLM agents."""
    db_path = os.path.join(project_root, ".code-review-graph", "graph.db")
    if not os.path.exists(db_path):
        return ""
    
    adapter = GraphAdapter(db_path)
    lines = ["--- SYSTEM BLAST RADIUS CONTEXT ---"]
    for f in files:
        # Check if f is absolute or relative
        f_abs = f if os.path.isabs(f) else os.path.join(project_root, f)
        blast = compute_blast_radius(adapter, f_abs)
        if blast["total_impacted_files"] > 0:
            lines.append(f"File: {os.path.basename(f)} | Blast Radius: {blast['total_impacted_files']} files")
            lines.append(f"  Impacted: {', '.join([os.path.basename(x) for x in blast['impacted_files'][:5]])}")
    return "\n".join(lines) + "\n"
