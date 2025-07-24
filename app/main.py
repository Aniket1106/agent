from fastapi import FastAPI
from routers.routes import router
from db.db import startup_db, mongo_db
from Utils.vector_store import vector_store
from Utils.text_processing import extract_text_from_pptx  # Your updated extraction function
import boto3
import os
from dotenv import load_dotenv , find_dotenv
from middleware.auth import BearerAuthMiddleware


load_dotenv(find_dotenv())
                                                                                                                       
# Setup S3 client
s3_client = boto3.client(
    "s3",
    aws_access_key_id=os.getenv("AWS_ACCESS_KEY"),
    aws_secret_access_key=os.getenv("AWS_SECRET_KEY"),
)

S3_BUCKET_NAME = os.getenv("S3_BUCKET_NAME")
S3_PPTX_FOLDER = os.getenv("S3_PPTX_FOLDER")

# Configuration
JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY")  # Use environment variable in production
ALGORITHM = "HS256"

app = FastAPI()
app.include_router(router)

app.add_middleware(
    BearerAuthMiddleware,
    secret_key=JWT_SECRET_KEY,
    algorithm=ALGORITHM,
)


@app.on_event("startup")
async def on_startup():
    await startup_db()
    print("🔁 Checking for new PPTX files in S3...")
    extract_text_from_pptx(vector_store, s3_client, S3_BUCKET_NAME, S3_PPTX_FOLDER)
