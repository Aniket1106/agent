import io
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from PIL import Image
import pytesseract
from langchain.text_splitter import RecursiveCharacterTextSplitter
from langchain.schema import Document
from PyPDF2 import PdfReader
from docx import Document as DocxDocument

from app.Utils.file_utils1 import (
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

def extract_text_from_files(vector_store, s3_client, bucket, folder_prefix):
    documents = []
    processed_hashes = get_all_processed_hashes(vector_store)

    response = s3_client.list_objects_v2(Bucket=bucket, Prefix=folder_prefix)
    contents = response.get("Contents")
    if not contents:
        print(f"📂 No files found in {bucket}/{folder_prefix}")
        return []

    for obj in contents:
        key = obj["Key"]
        if not key.endswith((".pptx", ".pdf", ".docx")):
            continue

        obj = s3_client.get_object(Bucket=bucket, Key=key)
        file_bytes = obj["Body"].read()
        file_hash = calculate_file_hash_from_bytes(file_bytes)

        if is_file_processed(file_hash, processed_hashes):
            continue

        print(f"📝 Processing new file: {key}")
        full_text = ""
        file_type = key.lower().split(".")[-1]

        try:
            if file_type == "pptx":
                prs = Presentation(io.BytesIO(file_bytes))
                for slide_num, slide in enumerate(prs.slides):
                    slide_text = ""
                    for shape in slide.shapes:
                        if hasattr(shape, "text") and shape.text.strip():
                            slide_text += shape.text + "\n"
                        if shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
                            slide_text += extract_text_from_image(shape.image.blob) + "\n"

                    if not slide_text.strip():
                        print(f"⚠️ Slide {slide_num+1} in '{key}' is empty.")
                        continue

                    chunks = RecursiveCharacterTextSplitter(
                        chunk_size=1250,
                        chunk_overlap=500
                    ).split_text(slide_text)

                    for i, chunk in enumerate(chunks):
                        metadata = {
                            "file_name": key.split("/")[-1],
                            "slide": slide_num + 1,
                            "chunk_index": i + 1,
                            "file_hash": file_hash
                        }
                        print(f"🔹 Adding to vector store:\n - Chunk: {chunk[:100]}...\n - Metadata: {metadata}")
                        vector_store.add_texts(texts=[chunk], metadatas=[metadata])
                        documents.append(Document(page_content=chunk, metadata=metadata))


            elif file_type == "pdf":
                reader = PdfReader(io.BytesIO(file_bytes))
                for i, page in enumerate(reader.pages):
                    text = page.extract_text() or ""
                    full_text += text + "\n"

            elif file_type == "docx":
                doc = DocxDocument(io.BytesIO(file_bytes))
                full_text = "\n".join([para.text for para in doc.paragraphs if para.text.strip()])

            if file_type in ["pdf", "docx"] and full_text.strip():
                chunks = RecursiveCharacterTextSplitter(
                    chunk_size=1250,
                    chunk_overlap=500
                ).split_text(full_text)

                for i, chunk in enumerate(chunks):
                    metadata = {
                        "file_name": key.split("/")[-1],
                        "chunk_index": i + 1,
                        "file_hash": file_hash
                    }
                    print(f"🔹 Adding to vector store:\n - Chunk: {chunk[:100]}...\n - Metadata: {metadata}")
                    vector_store.add_texts(texts=[chunk], metadatas=[metadata])
                    documents.append(Document(page_content=chunk, metadata=metadata))

        except Exception as e:
            print(f"❌ Error processing {key}: {e}")
            continue

    print(f"✅ Extracted {len(documents)} new chunks.")
    return documents
