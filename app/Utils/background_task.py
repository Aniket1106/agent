import os
import time
import boto3
from app.Utils.vector_store import init_vector_store
from app.Utils.text_processing import extract_text_from_files

from dotenv import load_dotenv
load_dotenv()
def monitor_s3():
    print("🧠 Starting S3 monitor...")

    # Initialize vector store
    vs = init_vector_store()
    if vs is None:
        print("❌ Vector store initialization failed. Exiting background task.")
        return

    # Load S3 config directly from environment variables
    aws_access_key = os.getenv("AWS_ACCESS_KEY")
    aws_secret_key = os.getenv("AWS_SECRET_KEY")
    s3_bucket_name = os.getenv("S3_BUCKET_NAME")
    s3_folder = os.getenv("S3_PPTX_FOLDER") # optional fallback

    if not aws_access_key or not aws_secret_key or not s3_bucket_name:
        print("❌ Missing S3 configuration in environment variables.")
        return

    # Connect to S3
    s3_client = boto3.client(
        "s3",
        aws_access_key_id=aws_access_key,
        aws_secret_access_key=aws_secret_key,
    )

    # Run continuous monitor
    while True:
        try:
            print("🔁 Checking S3 for new files...")
            extract_text_from_files(vs, s3_client, s3_bucket_name, s3_folder)
        except Exception as e:
            print(f"❌ Background monitor error: {e}")
        time.sleep(30)
