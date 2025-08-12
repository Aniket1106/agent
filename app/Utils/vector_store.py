import os
from pinecone import Pinecone
from langchain_pinecone import PineconeVectorStore
from app.Utils.llm_chain import embedding_model
from dotenv import load_dotenv

load_dotenv()

def init_vector_store():
    try:
        api_key = os.getenv("PINECONE_API_KEY")
        index_name = os.getenv("PINECONE_INDEX_NAME")
        

        if not api_key:
            print("❌ Missing Pinecone API key in environment variables.")
            return None

        if not index_name:
            print("❌ Missing Pinecone index name in environment variables.")
            return None

        # Initialize Pinecone client
        pc = Pinecone(api_key=api_key)

        # Check if index exists
        existing_indexes = [i['name'] for i in pc.list_indexes()]
        if index_name not in existing_indexes:
            print(f"ℹ️ Index '{index_name}' not found. Please create it in your Pinecone console.")
            return None

        # No need to call pc.Index here — LangChain's Pinecone wrapper handles it
        vector_store = PineconeVectorStore(
            index_name=index_name,
            embedding=embedding_model,
            pinecone_api_key=api_key,
        )

        

        print("✅ Connected to Pinecone vector store.")
        return vector_store

    except Exception as e:
        print(f"❌ Vector store connection error: {e}")
        return None
