from openai import OpenAI
from dotenv import load_dotenv
import os

load_dotenv()

client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
transcript = "There is smoke in my kitchen and its spreading"
print("Before API call")

response = client.responses.create(
    model="gpt-4.1-mini",
    input=[
        {
            "role": "system",
            "content": "You are an emergency call analysis assistant."
        },
        {
            "role": "user",
            "content": transcript
        }
    ]
)  

print("After API call")
print("Raw response:")
print(response)