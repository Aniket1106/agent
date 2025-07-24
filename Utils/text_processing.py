import io
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from PIL import Image
import pytesseract
from langchain.text_splitter import RecursiveCharacterTextSplitter
from langchain.schema import Document

from Utils.file_utils1 import (
    calculate_file_hash_from_bytes,
    is_file_processed,
    get_all_processed_hashes
)

def extract_text_from_image(image_blob):
    try:
        img = Image.open(io.BytesIO(image_blob))
        return pytesseract.image_to_string(img)
    except Exception as e:
        print(f"OCR error: {e}")
        return ""

def extract_text_from_pptx(vector_store, s3_client, bucket, folder_prefix):
    documents = []

    processed_hashes = get_all_processed_hashes(vector_store)

    response = s3_client.list_objects_v2(Bucket=bucket, Prefix=folder_prefix)
    contents = response.get("Contents")
    if not contents:
        print(f"📂 No PPTX files found in {bucket}/{folder_prefix}")
        return []

    pptx_keys = [
        obj["Key"] for obj in contents
        if obj["Key"].endswith(".pptx")
    ]

    for key in pptx_keys:
        obj = s3_client.get_object(Bucket=bucket, Key=key)
        file_bytes = obj["Body"].read()
        file_hash = calculate_file_hash_from_bytes(file_bytes)

        if is_file_processed(file_hash, processed_hashes):
            continue

        print(f"📝 Processing new file: {key}")

        try:
            prs = Presentation(io.BytesIO(file_bytes))
        except Exception as e:
            print(f"❌ Failed to read {key}: {e}")
            continue

        for slide_num, slide in enumerate(prs.slides):
            full_text = ""

            for shape in slide.shapes:
                if hasattr(shape, "text") and shape.text.strip():
                    full_text += shape.text + "\n"

                if shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
                    try:
                        image_text = extract_text_from_image(shape.image.blob)
                        full_text += image_text + "\n"
                    except Exception as e:
                        print(f"Error on slide {slide_num+1} in {key}: {e}")

            if not full_text.strip():
                print(f"⚠️ Slide {slide_num+1} in '{key}' is empty.")
                continue

            chunks = RecursiveCharacterTextSplitter(
                chunk_size=1200,
                chunk_overlap=500
            ).split_text(full_text)

            for i, chunk in enumerate(chunks):
                metadata = {
                    "file_name": key.split("/")[-1],
                    "slide": slide_num + 1,
                    "chunk_index": i + 1,
                    "file_hash": file_hash
                }
                vector_store.add_texts(texts=[chunk], metadatas=[metadata])
                documents.append(Document(page_content=chunk, metadata=metadata))

    print(f"✅ Extracted {len(documents)} new chunks.")
    return documents
