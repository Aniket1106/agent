from fastapi import FastAPI
from routes import router
from db import startup_db, mongo_db
from vector_store import vector_store
from text_processing import extract_text_from_pptx  # Your updated extraction function
import boto3
import os
from dotenv import load_dotenv

load_dotenv()
                                                                                                                        
# Setup S3 client
s3_client = boto3.client(
    "s3",
    aws_access_key_id=os.getenv("AWS_ACCESS_KEY"),
    aws_secret_access_key=os.getenv("AWS_SECRET_KEY"),
)

S3_BUCKET_NAME = os.getenv("S3_BUCKET_NAME")
S3_PPTX_FOLDER = os.getenv("S3_PPTX_FOLDER")

app = FastAPI()
app.include_router(router)

@app.on_event("startup")
async def on_startup():
    await startup_db()
    print("🔁 Checking for new PPTX files in S3...")
    extract_text_from_pptx(vector_store, s3_client, S3_BUCKET_NAME, S3_PPTX_FOLDER)
