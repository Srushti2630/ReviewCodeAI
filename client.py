import asyncio
import os
import sys

from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain_mcp_adapters.tools import load_mcp_tools
from langchain_openai import ChatOpenAI
from langgraph.prebuilt import create_react_agent
from langchain_core.messages import HumanMessage


def load_env_value(key: str, env_file: str = ".env") -> str | None:
    """Load a single env var from .env file."""
    if not os.path.exists(env_file):
        return None

    with open(env_file, "r", encoding="utf-8") as file:
        for raw_line in file:
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue

            name, value = line.split("=", 1)
            if name.strip() != key:
                continue

            cleaned_value = value.strip().strip('"').strip("'")
            if cleaned_value:
                os.environ[key] = cleaned_value
                return cleaned_value

    return None


async def main():
    # Load API key before starting the server to avoid spawning subprocess when missing
    hf_api_key = (
        load_env_value("HF_API_KEY")
        or load_env_value("HUGGINGFACE_API_KEY")
        or load_env_value("HUGGINGFACEHUB_API_TOKEN")
    )

    if not hf_api_key:
        print("Missing Hugging Face API key in .env — aborting client run.")
        return

    # Get the file to review from terminal arguments or user input
    if len(sys.argv) > 1:
        target_path = sys.argv[1]
    else:
        target_path = input("Enter the file or directory path you want to review: ").strip()

    if not os.path.exists(target_path):
        print(f"Error: Path '{target_path}' not found.")
        return

    # Determine project root and file to review
    if os.path.isdir(target_path):
        project_root = os.path.abspath(target_path)
        print(f"Directory detected: {project_root}")
        py_files = [f for f in os.listdir(project_root) if f.endswith(".py")]
        if not py_files:
            print("No Python files found in this directory.")
            return
        print("Python files found:")
        for idx, f in enumerate(py_files):
            print(f"{idx + 1}. {f}")
        choice = input("Select a file number to review (or enter filename): ").strip()
        if choice.isdigit() and 1 <= int(choice) <= len(py_files):
            file_to_review = os.path.join(project_root, py_files[int(choice) - 1])
        else:
            file_to_review = os.path.join(project_root, choice)
    else:
        file_to_review = os.path.abspath(target_path)
        project_root = os.path.dirname(file_to_review)

    if not os.path.exists(file_to_review):
        print(f"Error: File '{file_to_review}' not found.")
        return

    # MCP Server Config (Dynamic)
    main_py_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "main.py"))
    server_config = {
        "demo_server": {
            "transport": "stdio",
            "command": sys.executable,
            "args": [main_py_path],
        },
        "code_review_graph": {
            "transport": "stdio",
            "command": sys.executable,
            "args": ["-m", "code_review_graph", "serve"],
            "cwd": project_root,
        }
    }

    with open(file_to_review, "r") as f:
        code_content = f.read()

    client = MultiServerMCPClient(server_config)

    async with client.session("demo_server") as demo_session, \
               client.session("code_review_graph") as graph_session:
        demo_tools = await load_mcp_tools(demo_session)
        graph_tools = await load_mcp_tools(graph_session)
        tools = demo_tools + graph_tools
        print(f"Loaded tools: {[tool.name for tool in tools]}")

        llm = ChatOpenAI(
            model="Qwen/Qwen2.5-7B-Instruct",
            temperature=0,
            api_key=hf_api_key,
            base_url="https://router.huggingface.co/v1",
        )

        agent = create_react_agent(llm, tools)

        prompt = f"""
You are an expert code reviewer.

Currently reviewing: `{file_to_review}`

1. Use the `pythonreview` tool to analyze the provided code.
2. Use the `code-review-graph` tools to understand relationships with other files in the project.
3. Check for any logical bugs, security risks, or performance bottlenecks.
4. Provide a structured report with scores and a corrected version of the code.

Code from `{file_to_review}`:
{code_content}
"""

        print("\nRunning AI Code Review...\n")

        result = await agent.ainvoke({
            "messages": [HumanMessage(content=prompt)]
        })

        print("FINAL REVIEW REPORT\n")
        print(result["messages"][-1].content)


if __name__ == "__main__":
    asyncio.run(main())
