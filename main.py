from mcp.server.fastmcp import FastMCP
from pylint.lint import Run
from io import StringIO
try:
    from clang import cindex
    HAS_CLANG = True
except ImportError:
    cindex = None
    HAS_CLANG = False

import sys
import os
import tempfile
import textwrap

from review_core import analyze_python_code_json
from logging_config import setup_logging, get_logger

setup_logging()
logger = get_logger(__name__)

mcp = FastMCP("Demo")


# ---------------------------
# BASIC TOOL
# ---------------------------
@mcp.tool()
def add(a: int, b: int) -> int:
    """Add two numbers"""
    return a + b


# ---------------------------
# PYTHON LINTER
# ---------------------------
@mcp.tool()
def pylintcheck(code: str) -> str:
    code = textwrap.dedent(code)

    with tempfile.NamedTemporaryFile(delete=False, suffix=".py", mode="w") as f:
        f.write(code)
        temp_file = f.name

    pylint_output = StringIO()

    try:
        old_stdout = sys.stdout
        sys.stdout = pylint_output

        Run([temp_file, "--score=n"], exit=False)

    except Exception as e:
        return str(e)

    finally:
        sys.stdout = old_stdout
        if os.path.exists(temp_file):
            os.remove(temp_file)

    return pylint_output.getvalue()


@mcp.tool()
def pythonreview(
    code: str,
    file_path: str = "submitted.py",
    project_root: str | None = None,
) -> str:
    """Return structured Python review JSON with findings, scores, and report."""
    return analyze_python_code_json(code, file_path, project_root)


# ---------------------------
# CPP ERROR SIMPLIFIER
# ---------------------------
def simplify_cpp_errors(error_output: str) -> str:
    import re

    simplified = []

    for line in error_output.splitlines():
        match = re.search(r":(\d+):\d+: error: (.+)", line)
        if match:
            line_no, message = match.groups()

            if "expected ')'" in message:
                message = "Missing ')'"
            elif "expected ';'" in message:
                message = "Missing semicolon"
            elif "expected '}'" in message:
                message = "Missing closing brace '}'"
            elif "expected primary-expression" in message:
                message = "Invalid or incomplete statement"
            elif "cannot declare" in message:
                message = "Invalid function declaration"

            simplified.append(f"Line {line_no}: {message}")

    return "\n".join(simplified)


# ---------------------------
# CPP LINTER
# ---------------------------
def configure_libclang() -> None:
    """Configure libclang from env or a common local Windows install path."""
    configured_path = (
        os.getenv("LIBCLANG_PATH")
        or os.getenv("LLVM_LIBCLANG_PATH")
        or r"D:\llvm\bin\libclang.dll"
    )
    if os.path.exists(configured_path):
        cindex.Config.set_library_file(configured_path)


if HAS_CLANG:
    configure_libclang()


@mcp.tool()
def cpplinter(code: str) -> str:
    code = textwrap.dedent(code)

    with tempfile.NamedTemporaryFile(delete=False, suffix=".cpp", mode="w") as f:
        f.write(code)
        temp_file = f.name

    try:
        index = cindex.Index.create()

        tu = index.parse(temp_file, args=["-std=c++17"])
        diagnostics = tu.diagnostics

        if not diagnostics:
            return "No issues found."

        results = [
            f"{d.severity} | Line {d.location.line}: {d.spelling}"
            for d in diagnostics
        ]

        return "\n".join(results)

    except Exception as e:
        return f"Error during analysis: {e}"

    finally:
        if os.path.exists(temp_file):
            os.remove(temp_file)


# ---------------------------
# RUN SERVER
# ---------------------------
if __name__ == "__main__":
    logger.info("Starting MCP server (Demo)")
    mcp.run()
