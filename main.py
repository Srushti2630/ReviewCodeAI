from mcp.server.fastmcp import FastMCP
from pylint.lint import Run
from io import StringIO
import sys
from clang import cindex
import os
import tempfile
import textwrap
import subprocess
mcp=FastMCP("Demo")
import os
from dotenv import load_dotenv
from huggingface_hub import InferenceClient



@mcp.tool()
def add(a:int , b: int) -> int:
    """ Adding two numbers"""
    return a+b


# @mcp.tool()
# def greet(name:str) -> str:
#     """Greet Messgae"""
#     return f"Hello {name} , Welcome to Demo MCP"



@mcp.tool()
def pylintcheck(code:str) -> str:
    # """ We will check for Python Code"""
    # with tempfile.NamedTemporaryFile(delete=False,suffix=".py",mode="w") as f:
    #     f.write(code)
    #     temp_file=f.name

    # try:
    #     result=subprocess.run(
    #         ["python","-m","pylint",temp_file , "--score=n","--report=n"],
    #         capture_output=True,
    #         text=True,
    #          )
    #     output=result.stdout + result.stderr
    # except Exception as e:
    #     output=str(e)
    # finally:
    #     if os.path.exists(temp_file):
    #      os.remove(temp_file)
    # return output
    # all of the above is a Subprocess so how much time will it take cannot be told
    # will be using Pylint as an API now.
    
     code=textwrap.dedent(code)
     with tempfile.NamedTemporaryFile(delete=False,suffix=".py",mode="w") as f:
        f.write(code)
        temp_file=f.name
     pylint_output=StringIO()   

     try:
        oldstdout=sys.stdout
        sys.stdout=pylint_output
        
        Run([temp_file,"--score=n"],exit=False)
     except Exception as E:
         return str(E)

     finally:
        sys.stdout=oldstdout
        if os.path.exists(temp_file):
            os.remove(temp_file)   
     return pylint_output.getvalue()



def simplify_cpp_errors(error_output):
    import re
    simplified = []

    lines = error_output.splitlines()

    for line in lines:
        match = re.search(r":(\d+):\d+: error: (.+)", line)
        if match:
            line_no = match.group(1)
            message = match.group(2)

            if "expected ')'" in message:
                message = "Missing ')'"

            elif "expected ';'" in message:
                message = "Missing semicolon"

            elif "expected '}'" in message:
                message = "Missing closing brace '}'"

            elif "expected primary-expression" in message:
                message = "Invalid or incomplete statement"

            elif "cannot declare" in message:
                message = "Invalid function declaration (check brackets)"

            simplified.append(f"Line {line_no}: {message}")

    return "\n".join(simplified)

cindex.Config.set_library_file(
    r"C:\Program Files\LLVM\bin\libclang.dll"
    # comment above one if not needed. 
    # if somewhere another like 
    # r"D:\llvm\bin\libclang.dll"
)

@mcp.tool()
def cpplinter(code:str) -> str:
    code=textwrap.dedent(code)
    with tempfile.NamedTemporaryFile(delete=False,suffix=".cpp",mode="w") as f:
        f.write(code)
        temp_file=f.name
    try:
        index = cindex.Index.create()

        translation_unit = index.parse(
            temp_file,
            args=["-std=c++17"],
        )

        diagnostics = translation_unit.diagnostics

        if not diagnostics:
            return "No issues found ✅"

        results = []
        for diag in diagnostics:
            results.append(
                f"{diag.severity} | Line {diag.location.line}: {diag.spelling}"
            )

        return "\n".join(results)
    
    except Exception as e:
        return f"Error During Analysis : {str(e)}"
    
    finally:
       if os.path.exists(temp_file):
          os.remove(temp_file)           

    
@mcp.tool()
def aiexplanation(code:str) -> str:
    load_dotenv()
    api_token=os.getenv("HUGGINGFACEHUB_ACCESS_TOKEN")
    client=InferenceClient(api_key=api_token)

    system_instruction=("You are a Senior Manager at a Software Company "
    "Your task is to analyze the code and provide the error explanation and possible solution in simple terms"
    "It should be concise and easy to understand for a developer."
    "Focus on providing actionable insights to fix the code issues quickly.")

    response=client.chat_completion(
       model="Qwen/Qwen2.5-7B-Instruct",
       messages=[
           {"role":"system","content":system_instruction},
       ],
       max_tokens=1000
      )
    return response.choices[0].message.content


if __name__ == "__main__":
    mcp.run()