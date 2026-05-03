"""Deterministic review helpers for the MCP code review assistant."""

from __future__ import annotations

import ast
import json
import os
import sys
import tempfile
import textwrap
from dataclasses import dataclass
from io import StringIO
from typing import Any

from pylint.lint import Run
from logging_config import setup_logging, get_logger

setup_logging()
logger = get_logger(__name__)


SEVERITY_WEIGHTS = {
    "critical": 35,
    "high": 20,
    "medium": 10,
    "low": 4,
}

PYLINT_TYPE_TO_CATEGORY = {
    "fatal": "bug",
    "error": "bug",
    "warning": "quality",
    "refactor": "quality",
    "convention": "style",
    "information": "quality",
}

PYLINT_TYPE_TO_SEVERITY = {
    "fatal": "critical",
    "error": "high",
    "warning": "medium",
    "refactor": "low",
    "convention": "low",
    "information": "low",
}


@dataclass(frozen=True)
class Finding:
    """A line-level review finding with enough structure for reports or UIs."""

    line: int
    category: str
    severity: str
    source: str
    code: str
    message: str
    recommendation: str
    confidence: float

    def as_dict(self, file_path: str) -> dict[str, Any]:
        return {
            "file": file_path,
            "line": self.line,
            "category": self.category,
            "severity": self.severity,
            "source": self.source,
            "code": self.code,
            "message": self.message,
            "recommendation": self.recommendation,
            "confidence": self.confidence,
        }


class MetricsVisitor(ast.NodeVisitor):
    """Collect lightweight AST metrics for scoring and review context."""

    def __init__(self) -> None:
        self.functions = 0
        self.classes = 0
        self.branches = 0
        self.loops = 0
        self.exception_handlers = 0
        self.max_function_complexity = 0

    def visit_FunctionDef(self, node: ast.FunctionDef) -> Any:
        self.functions += 1
        self.max_function_complexity = max(
            self.max_function_complexity,
            self._function_complexity(node),
        )
        self.generic_visit(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> Any:
        self.visit_FunctionDef(node)

    def visit_ClassDef(self, node: ast.ClassDef) -> Any:
        self.classes += 1
        self.generic_visit(node)

    def visit_If(self, node: ast.If) -> Any:
        self.branches += 1
        self.generic_visit(node)

    def visit_For(self, node: ast.For) -> Any:
        self.loops += 1
        self.generic_visit(node)

    def visit_AsyncFor(self, node: ast.AsyncFor) -> Any:
        self.visit_For(node)

    def visit_While(self, node: ast.While) -> Any:
        self.loops += 1
        self.generic_visit(node)

    def visit_ExceptHandler(self, node: ast.ExceptHandler) -> Any:
        self.exception_handlers += 1
        self.generic_visit(node)

    @staticmethod
    def _function_complexity(node: ast.AST) -> int:
        complexity_nodes = (
            ast.If,
            ast.For,
            ast.AsyncFor,
            ast.While,
            ast.Try,
            ast.ExceptHandler,
            ast.BoolOp,
            ast.IfExp,
            ast.comprehension,
        )
        return 1 + sum(isinstance(child, complexity_nodes) for child in ast.walk(node))


def analyze_python_code(
    code: str,
    file_path: str = "submitted.py",
    project_root: str | None = None,
) -> dict[str, Any]:
    """Return a deterministic structured review payload for Python source code."""

    normalized_code = textwrap.dedent(code).strip("\n") + "\n"
    findings = _run_pylint(normalized_code, project_root)
    ast_findings, metrics = _analyze_ast(normalized_code)
    findings.extend(ast_findings)

    finding_dicts = [finding.as_dict(file_path) for finding in findings]
    scores = _calculate_scores(finding_dicts)

    payload = {
        "file": file_path,
        "language": "python",
        "summary": {
            "lines_analyzed": _count_logical_lines(normalized_code),
            "total_findings": len(finding_dicts),
            "critical_findings": _count_by_severity(finding_dicts, "critical"),
            "high_findings": _count_by_severity(finding_dicts, "high"),
            "overall_score": scores["overall"],
        },
        "scores": scores,
        "metrics": metrics,
        "findings": finding_dicts,
    }
    payload["report"] = format_review_report(payload)
    return payload


def analyze_python_code_json(
    code: str,
    file_path: str = "submitted.py",
    project_root: str | None = None,
) -> str:
    """Return the review payload as stable, pretty JSON."""

    return json.dumps(
        analyze_python_code(code, file_path, project_root),
        indent=2,
        sort_keys=True,
    )


def format_review_report(payload: dict[str, Any]) -> str:
    """Create a concise Markdown report from a structured review payload."""

    summary = payload["summary"]
    scores = payload["scores"]
    findings = payload["findings"]
    lines = [
        "# Code Review Report",
        "",
        "## Summary",
        f"- Overall score: {summary['overall_score']}/100",
        f"- Lines analyzed: {summary['lines_analyzed']}",
        f"- Findings: {summary['total_findings']}",
        "",
        "## Category Scores",
        f"- Security: {scores['security']}/100",
        f"- Performance: {scores['performance']}/100",
        f"- Quality: {scores['quality']}/100",
        f"- Style: {scores['style']}/100",
        "",
        "## Findings",
    ]

    if not findings:
        lines.append("- No issues found.")
        return "\n".join(lines)

    for finding in findings:
        lines.append(
            "- [{severity}] {category} line {line}: {message} "
            "Recommendation: {recommendation} Confidence: {confidence:.2f}".format(
                severity=finding["severity"].upper(),
                category=finding["category"],
                line=finding["line"],
                message=finding["message"],
                recommendation=finding["recommendation"],
                confidence=finding["confidence"],
            )
        )

    return "\n".join(lines)


def _run_pylint(code: str, project_root: str | None = None) -> list[Finding]:
    temp_file = ""
    stdout = StringIO()
    stderr = StringIO()
    old_stdout = sys.stdout
    old_stderr = sys.stderr

    try:
        with tempfile.NamedTemporaryFile(
            delete=False,
            suffix=".py",
            mode="w",
            encoding="utf-8",
        ) as file:
            file.write(code)
            temp_file = file.name

        sys.stdout = stdout
        sys.stderr = stderr
        pylint_args = [
            temp_file,
            "--score=n",
            "--output-format=json",
            "--reports=n",
        ]
        if project_root:
            normalized_root = os.path.abspath(project_root)
            pylint_args.append(
                "--init-hook=import sys; sys.path.insert(0, %r)" % normalized_root
            )
        Run(pylint_args, exit=False)
    except Exception as exc:
        logger.exception("Pylint run failed")
        return [
            Finding(
                line=1,
                category="bug",
                severity="high",
                source="pylint",
                code="pylint-runtime-error",
                message=f"Pylint could not analyze the code: {exc}",
                recommendation="Check the local pylint installation and retry.",
                confidence=0.8,
            )
        ]
    finally:
        sys.stdout = old_stdout
        sys.stderr = old_stderr
        if temp_file and os.path.exists(temp_file):
            os.remove(temp_file)

    output = stdout.getvalue().strip()
    if not output:
        return []

    try:
        messages = json.loads(output)
    except json.JSONDecodeError:
        return [
            Finding(
                line=1,
                category="quality",
                severity="low",
                source="pylint",
                code="pylint-output-parse-error",
                message="Pylint returned output that was not valid JSON.",
                recommendation="Inspect the raw pylint output or update pylint.",
                confidence=0.6,
            )
        ]

    findings: list[Finding] = []
    for message in messages:
        message_type = message.get("type", "warning")
        findings.append(
            Finding(
                line=int(message.get("line") or 1),
                category=PYLINT_TYPE_TO_CATEGORY.get(message_type, "quality"),
                severity=PYLINT_TYPE_TO_SEVERITY.get(message_type, "medium"),
                source="pylint",
                code=message.get("symbol") or message.get("message-id") or "pylint",
                message=message.get("message", "Pylint reported an issue."),
                recommendation=_recommend_for_pylint(message.get("symbol", "")),
                confidence=0.9,
            )
        )

    return findings


def _analyze_ast(code: str) -> tuple[list[Finding], dict[str, int]]:
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        finding = Finding(
            line=exc.lineno or 1,
            category="bug",
            severity="critical",
            source="ast",
            code="syntax-error",
            message=exc.msg,
            recommendation="Fix the syntax error before running semantic review.",
            confidence=0.99,
        )
        return [finding], _empty_metrics()

    visitor = MetricsVisitor()
    visitor.visit(tree)
    metrics = {
        "functions": visitor.functions,
        "classes": visitor.classes,
        "branches": visitor.branches,
        "loops": visitor.loops,
        "exception_handlers": visitor.exception_handlers,
        "max_function_complexity": visitor.max_function_complexity,
    }

    findings: list[Finding] = []
    findings.extend(_security_findings(tree))
    findings.extend(_bug_findings(tree))
    findings.extend(_performance_findings(tree))

    if visitor.max_function_complexity > 10:
        findings.append(
            Finding(
                line=1,
                category="quality",
                severity="medium",
                source="ast",
                code="high-complexity",
                message=(
                    "One function has cyclomatic complexity "
                    f"{visitor.max_function_complexity}."
                ),
                recommendation="Split complex branching into smaller functions.",
                confidence=0.82,
            )
        )

    return findings, metrics


def _security_findings(tree: ast.AST) -> list[Finding]:
    findings: list[Finding] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            function_name = _call_name(node.func)
            if function_name in {"eval", "exec"}:
                findings.append(
                    Finding(
                        line=node.lineno,
                        category="security",
                        severity="critical",
                        source="ast",
                        code="dynamic-code-execution",
                        message=f"Use of {function_name} can execute untrusted input.",
                        recommendation="Replace dynamic execution with explicit parsing.",
                        confidence=0.95,
                    )
                )
            if function_name in {"subprocess.run", "subprocess.Popen", "os.system"}:
                if _has_shell_true(node):
                    findings.append(
                        Finding(
                            line=node.lineno,
                            category="security",
                            severity="high",
                            source="ast",
                            code="shell-injection-risk",
                            message="Shell execution with shell=True can enable injection.",
                            recommendation="Pass arguments as a list and keep shell=False.",
                            confidence=0.9,
                        )
                    )
        if isinstance(node, ast.ExceptHandler) and node.type is None:
            findings.append(
                Finding(
                    line=node.lineno,
                    category="quality",
                    severity="medium",
                    source="ast",
                    code="bare-except",
                    message="Bare except catches system-exiting exceptions too.",
                    recommendation="Catch a specific exception type.",
                    confidence=0.9,
                )
            )

    return findings


def _bug_findings(tree: ast.AST) -> list[Finding]:
    findings: list[Finding] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Div, ast.FloorDiv, ast.Mod)):
            if isinstance(node.right, ast.Constant) and node.right.value == 0:
                findings.append(
                    Finding(
                        line=node.lineno,
                        category="bug",
                        severity="critical",
                        source="ast",
                        code="division-by-zero",
                        message="Expression divides by zero.",
                        recommendation="Validate the denominator before division.",
                        confidence=0.99,
                    )
                )
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            mutable_defaults = [
                default
                for default in node.args.defaults
                if isinstance(default, (ast.List, ast.Dict, ast.Set))
            ]
            if mutable_defaults:
                findings.append(
                    Finding(
                        line=node.lineno,
                        category="bug",
                        severity="medium",
                        source="ast",
                        code="mutable-default-argument",
                        message="Function uses a mutable default argument.",
                        recommendation="Use None as the default and create the object inside.",
                        confidence=0.92,
                    )
                )

    return findings


def _performance_findings(tree: ast.AST) -> list[Finding]:
    findings: list[Finding] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.For):
            for child in ast.walk(node):
                if child is node:
                    continue
                if isinstance(child, ast.Call) and _call_name(child.func) == "list.append":
                    findings.append(
                        Finding(
                            line=child.lineno,
                            category="performance",
                            severity="low",
                            source="ast",
                            code="append-loop",
                            message="A simple append loop may be replaceable with a comprehension.",
                            recommendation="Use a comprehension when it keeps the code readable.",
                            confidence=0.65,
                        )
                    )
                    break

    return findings


def _calculate_scores(findings: list[dict[str, Any]]) -> dict[str, int]:
    category_scores = {
        "security": 100,
        "performance": 100,
        "quality": 100,
        "style": 100,
    }

    for finding in findings:
        category = finding["category"]
        score_category = category if category in category_scores else "quality"
        penalty = SEVERITY_WEIGHTS.get(finding["severity"], 8)
        category_scores[score_category] = max(0, category_scores[score_category] - penalty)

    overall = round(
        (
            category_scores["security"] * 0.35
            + category_scores["quality"] * 0.3
            + category_scores["performance"] * 0.2
            + category_scores["style"] * 0.15
        )
    )
    return {"overall": overall, **category_scores}


def _count_logical_lines(code: str) -> int:
    return sum(1 for line in code.splitlines() if line.strip() and not line.strip().startswith("#"))


def _count_by_severity(findings: list[dict[str, Any]], severity: str) -> int:
    return sum(1 for finding in findings if finding["severity"] == severity)


def _recommend_for_pylint(symbol: str) -> str:
    recommendations = {
        "unused-import": "Remove the unused import.",
        "unused-variable": "Remove the unused variable or use it intentionally.",
        "undefined-variable": "Define the variable before using it.",
        "syntax-error": "Fix the syntax error reported by pylint.",
        "missing-function-docstring": "Add a docstring if this function is part of the public API.",
        "missing-module-docstring": "Add a module docstring when the module is intended for reuse.",
        "invalid-name": "Rename the symbol to match Python naming conventions.",
    }
    return recommendations.get(symbol, "Review and address the pylint diagnostic.")


def _call_name(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        parent = _call_name(node.value)
        return f"{parent}.{node.attr}" if parent else node.attr
    return ""


def _has_shell_true(node: ast.Call) -> bool:
    return any(
        keyword.arg == "shell"
        and isinstance(keyword.value, ast.Constant)
        and keyword.value.value is True
        for keyword in node.keywords
    )


def _empty_metrics() -> dict[str, int]:
    return {
        "functions": 0,
        "classes": 0,
        "branches": 0,
        "loops": 0,
        "exception_handlers": 0,
        "max_function_complexity": 0,
    }
