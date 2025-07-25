# from fastapi import FastAPI
# from routers.routes import router
# from db.db import startup_db, mongo_db
# from Utils.vector_store import vector_store
# from Utils.text_processing import extract_text_from_pptx  # Your updated extraction function
# import boto3
# import os
# from dotenv import load_dotenv , find_dotenv
# from middleware.auth import BearerAuthMiddleware


# load_dotenv(find_dotenv())
                                                                                                                       
# # Setup S3 client
# s3_client = boto3.client(
#     "s3",
#     aws_access_key_id=os.getenv("AWS_ACCESS_KEY"),
#     aws_secret_access_key=os.getenv("AWS_SECRET_KEY"),
# )

# S3_BUCKET_NAME = os.getenv("S3_BUCKET_NAME")
# S3_PPTX_FOLDER = os.getenv("S3_PPTX_FOLDER")

# # Configuration
# JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY")  # Use environment variable in production
# ALGORITHM = os.getenv("ALGORITHM")

# app = FastAPI()
# app.include_router(router)

# app.add_middleware(
#     BearerAuthMiddleware,
#     secret_key=JWT_SECRET_KEY,
#     algorithm=ALGORITHM,
# )


# @app.on_event("startup")
# async def on_startup():
#     await startup_db()
#     print("🔁 Checking for new PPTX files in S3...")
#     extract_text_from_pptx(vector_store, s3_client, S3_BUCKET_NAME, S3_PPTX_FOLDER)

import threading
import time
import os
import boto3
from dotenv import load_dotenv, find_dotenv
from fastapi import FastAPI

from route.routes import router
from db.db import startup_db, mongo_db
from Utils.vector_store import vector_store
from Utils.file_utils1 import (
    get_all_processed_hashes,
    is_file_processed,
    calculate_file_hash_from_bytes,
    fetch_existing_pptx
)
from Utils.text_processing import extract_text_from_files # ✅ Only import once
from middleware.auth import BearerAuthMiddleware

# Load environment variables
load_dotenv(find_dotenv())

# AWS S3 Config
s3_client = boto3.client(
    "s3",
    aws_access_key_id=os.getenv("AWS_ACCESS_KEY"),
    aws_secret_access_key=os.getenv("AWS_SECRET_KEY"),
)
S3_BUCKET_NAME = os.getenv("S3_BUCKET_NAME")
S3_PPTX_FOLDER = os.getenv("S3_PPTX_FOLDER")

# JWT Config
JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY")
ALGORITHM = "HS256"

# FastAPI app instance
app = FastAPI()
app.include_router(router)

# Add JWT Bearer middleware
app.add_middleware(
    BearerAuthMiddleware,
    secret_key=JWT_SECRET_KEY,
    algorithm=ALGORITHM,
)

# Background S3 monitoring thread
def monitor_s3_and_vectorstore():
    while True:
        try:
            print("🔁 Checking for new PPTX files in S3...")
            extract_text_from_files(vector_store, s3_client, S3_BUCKET_NAME, S3_PPTX_FOLDER)
        except Exception as e:
            print(f"❌ Error during background monitoring: {e}")
        time.sleep(600)  # Wait 10 minutes

# Startup hook
@app.on_event("startup")
async def on_startup():
    await startup_db()
    print("🚀 Starting app and background monitor...")

    thread = threading.Thread(target=monitor_s3_and_vectorstore, daemon=True)
    thread.start()
