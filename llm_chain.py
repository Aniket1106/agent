# llm.py
import os
from dotenv import load_dotenv
from langchain_ollama.embeddings import OllamaEmbeddings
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
    temperature=0,
    google_api_key=os.getenv("GOOGLE_API_KEY"),
    
    
)
# ✅ Initialize embedding model
embedding_model =  GoogleGenerativeAIEmbeddings(model="models/gemini-embedding-exp-03-07")


# we have to keep the updated knowledge about aws-Done 
# add more knowledge about aws which is not present in our data-Done
# remove I couldn't find a direct reference in the documents, but here's a general explanation. senetn-done
# remove Based on the documents sentence-Done
# remove The document also contains sentence-Done
# remove The document also contains sentence- Done
# api till next week better ui design -Pending
#Github-Donee
