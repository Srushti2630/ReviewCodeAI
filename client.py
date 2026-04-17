import asyncio
from mcp.client.stdio import stdio_client , StdioServerParameters
from mcp import ClientSession
import subprocess

async def main():
    server_param=StdioServerParameters(
        command="python",
        args=["main.py"]
    )


    async with stdio_client(server_param) as (read,write):
        async with ClientSession(read,write) as session:
            await session.initialize()

            tools=await session.list_tools()
            print("Available Tools:",tools)


            result = await session.call_tool(
                "add",
                {"a":5 , "b":7}
            )
            
            print("Add Result: " , result.structuredContent["result"])
            
            # result=await session.call_tool(
            #     "greet",
            #     {"name":"Krishna"}
            # )

            # print("Greeting",result.structuredContent["result"])
            
            result = await session.call_tool(
                  "pylintcheck",
                    {
                    "code": """
def sub(a, b):
    return a + b
"""
                     }
                  )
            print(result.content[0].text)
            a=result.content[0].text
            airesult=await session.call_tool(
                "aiexplanation",
                {
                    "code": a
                }
            )
            print("Ai Explanation")
            print(airesult)



            result=await session.call_tool(
                "cpplinter",
                {
                    "code": """
#include <iostream>
int main( {
  int x=1;
  return 0
}
"""         
                }
            )
            print("CPPLINT Output")
            print(result)
            b=result
            airesult=await session.call_tool(
                "aiexplanation",
                {
                    "code": b
                }
            )
            print("Ai Explanation")
            print(airesult)



asyncio.run(main())





# c , cpp , python 
# js , java ,  go , golang , typescript 