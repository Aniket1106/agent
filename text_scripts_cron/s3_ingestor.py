import os
import boto3
from dotenv import load_dotenv
from app.Utils.vector_store import init_vector_store
from text_scripts_cron.text_processing import extract_text_from_files

load_dotenv()

def main():
    print("🧠 Starting S3 ingestion...")

    vector_store = init_vector_store()
    if not vector_store:
        print("❌ Failed to initialize vector store")
        return

    aws_access_key = os.getenv("AWS_ACCESS_KEY")
    aws_secret_key = os.getenv("AWS_SECRET_KEY")
    bucket = os.getenv("S3_BUCKET_NAME")
    prefix = os.getenv("S3_PPTX_FOLDER")

    if not aws_access_key or not aws_secret_key or not bucket:
        print("❌ Missing AWS configuration.")
        return

    s3_client = boto3.client(
        "s3",
        aws_access_key_id=aws_access_key,
        aws_secret_access_key=aws_secret_key,
    )

    try:
        extract_text_from_files(vector_store, s3_client, bucket, prefix)
        print("✅ Ingestion complete.")
    except Exception as e:
        print(f"❌ Ingestion failed: {e}")

if __name__ == "__main__":
    main()
