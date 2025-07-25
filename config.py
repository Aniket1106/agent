CHROMA_DB_DIR = "./Bot_storage"
# PDF_DIR = "./Bot_files"
LLM_PARAMS = {
    "temperature": 1,
    "top_p": 0.95,
    "top_k": 64,
    "frequency_penalty": 0,
    "presence_penalty": 0
}
from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    app_name: str = "My FastAPI App"
    app_version: str = "1.0.0"
    debug: bool = True  # Used for uvicorn reload

    class Config:
        env_file = ".env"

settings = Settings()

