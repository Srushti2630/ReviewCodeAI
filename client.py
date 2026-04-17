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
    # MCP Server Config
    server_config = {
        "demo_server": {
            "transport": "stdio",
            "command": sys.executable,
            "args": ["main.py"],
        }
    }

    # Load API key before starting the server to avoid spawning subprocess when missing
    hf_api_key = (
        load_env_value("HF_API_KEY")
        or load_env_value("HUGGINGFACE_API_KEY")
        or load_env_value("HUGGINGFACEHUB_API_TOKEN")
    )

    if not hf_api_key:
        print("⚠️  Missing Hugging Face API key in .env — aborting client run.")
        return

    client = MultiServerMCPClient(server_config)

    async with client.session("demo_server") as session:
        tools = await load_mcp_tools(session)
        print(f"🧰 Loaded tools: {[tool.name for tool in tools]}")

        llm = ChatOpenAI(
            model="Qwen/Qwen2.5-7B-Instruct",
            temperature=0,
            api_key=hf_api_key,
            base_url="https://router.huggingface.co/v1",
        )

        agent = create_react_agent(llm, tools)

        prompt = """
You are an expert code reviewer.

1. Use the `pylintcheck` tool to analyze the code
2. Explain issues clearly
3. Provide corrected code

Code:
def sub(a, b):
    b = a / 0
      return b
"""

        print("\n🤖 Running AI Code Review...\n")

        result = await agent.ainvoke({
            "messages": [HumanMessage(content=prompt)]
        })

        print("📋 FINAL REVIEW REPORT\n")
        print(result["messages"][-1].content)


if __name__ == "__main__":
    asyncio.run(main())