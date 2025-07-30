import os
from pinecone import Pinecone
from langchain_pinecone import PineconeVectorStore
from text_scripts_cron.llm_chain_text_scripts import embedding_model
from dotenv import load_dotenv

load_dotenv()

def init_vector_store():
    try:
        api_key = os.getenv("PINECONE_API_KEY")
        index_name = os.getenv("PINECONE_INDEX_NAME")

        if not api_key or not index_name:
            print("❌ Missing Pinecone API key or index name in environment variables.")
            return None

        pc = Pinecone(api_key=api_key)

        # 🔥 Directly connect to existing index
        index = pc.Index(index_name)

        vector_store = PineconeVectorStore(
            index=index,
            embedding=embedding_model,
        )

        print("✅ Connected to existing Pinecone vector store.")
        return vector_store

    except Exception as e:
        print(f"❌ Vector store connection error: {e}")
        return None
