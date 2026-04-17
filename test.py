import os
from dotenv import load_dotenv
from huggingface_hub import InferenceClient

load_dotenv()
api_token=os.getenv("HUGGINGFACEHUB_ACCESS_TOKEN")
client=InferenceClient(api_key=api_token)

question=input(str("Ask Your Doubt :"))
system_instruction=("You will be given a query answer that")
usermessage=question

response=client.chat_completion(
       model="Qwen/Qwen3.5-27B",
       messages=[
           {"role":"system","content":system_instruction},
           {"role":"user","content":usermessage}
       ],
       max_tokens=1000
      )

print(response.choices[0].message.content)