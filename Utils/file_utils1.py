# import os
# import hashlib
# from config import PDF_DIR

# def calculate_file_hash(file_path):
#     hasher = hashlib.md5()
#     with open(file_path, 'rb') as f:
#         hasher.update(f.read())
#     return hasher.hexdigest()

# def is_file_processed(file_hash, vector_store):
#     for doc in vector_store.get()["metadatas"]:
#         if doc.get("file_hash") == file_hash:
#             return True
#     return False

# def fetch_existing_pptx():
#     return [file for file in os.listdir(PDF_DIR) if file.endswith('.pptx')]




# ------------------------------------------------------------------------------------------------#

import hashlib
from dotenv import load_dotenv
import os

load_dotenv()  # Load from .env file

AWS_ACCESS_KEY = os.getenv("AWS_ACCESS_KEY")
AWS_SECRET_KEY = os.getenv("AWS_SECRET_KEY")
S3_BUCKET_NAME = os.getenv("S3_BUCKET_NAME")
S3_PPTX_FOLDER = os.getenv("S3_PPTX_FOLDER")

import hashlib

# Efficient hash calculator
def calculate_file_hash_from_bytes(file_bytes):
    hasher = hashlib.md5()
    hasher.update(file_bytes)
    return hasher.hexdigest()



# ✅ New: Create a set of all file_hashes from vector store
def get_all_processed_hashes(vector_store):
    try:
        return set(
            doc.get("file_hash")
            for doc in vector_store.get()["metadatas"]
            if doc.get("file_hash")
        )
    except Exception as e:
        print(f"Error while building hash set: {e}")
        return set()

# ✅ New: Check file hash quickly
def is_file_processed(file_hash, processed_hashes):
    return file_hash in processed_hashes

def fetch_existing_pptx(s3_client, bucket_name, folder_prefix):
    response = s3_client.list_objects_v2(Bucket=bucket_name, Prefix=folder_prefix)
    return [
        obj["Key"].split("/")[-1]
        for obj in response.get("Contents", [])
        if obj["Key"].endswith(".pptx")
    ]


