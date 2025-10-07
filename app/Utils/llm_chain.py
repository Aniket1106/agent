# llm.py
import os
from dotenv import load_dotenv

from langchain_core.prompts import PromptTemplate
from langchain_core.runnables import RunnableSequence
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_google_genai import GoogleGenerativeAIEmbeddings


import os
from dotenv import load_dotenv
# ✅ Load environment variables from .env file
load_dotenv()


# ✅ Initialize the LLM with env-provided API key
llm = ChatGoogleGenerativeAI(
    model="gemini-2.0-flash",
    temperature=0.3,
    top_p = 0.8,
    google_api_key=os.getenv("GOOGLE_API_KEY"),
    model_kwargs={"enable_search": True}

)
# ✅ Initialize embedding model
embedding_model =  GoogleGenerativeAIEmbeddings(
    model="models/gemini-embedding-exp-03-07",
    google_api_key=os.getenv("GOOGLE_API_KEY"),
)


