from langchain_chroma import Chroma
from config import CHROMA_DB_DIR
from app.Utils.llm_chain import embedding_model



vector_store = Chroma(
    persist_directory=CHROMA_DB_DIR,
    embedding_function=embedding_model
)
