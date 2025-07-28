from pydantic_settings import BaseSettings
from pydantic import Extra

class Settings(BaseSettings):
    aws_access_key: str
    aws_secret_key: str
    s3_bucket_name: str
    s3_pptx_folder: str
    jwt_secret_key: str
    algorithm: str
   
    class Config:
        env_file = ".env"
        extra = Extra.allow  # ✅ allow extra variables from .env

settings = Settings()
