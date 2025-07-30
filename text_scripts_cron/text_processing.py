import io
from datetime import datetime, timezone, timedelta
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from PIL import Image
import pytesseract
from PyPDF2 import PdfReader
from docx import Document as DocxDocument
from langchain.text_splitter import RecursiveCharacterTextSplitter
from langchain.schema import Document



#Used only in ppt for extarcting the text from images
def extract_text_from_image(image_blob):
    try:
        img = Image.open(io.BytesIO(image_blob))
        return pytesseract.image_to_string(img)
    except Exception as e:
        print(f"OCR error: {e}")
        return ""

# Function to extract text from ppt,pdf,docs file and add to vector store
def extract_text_from_files( vector_store,s3_client,bucket,folder_prefix,use_time_filter=True,hours=24
):
#variable documents is used to store the extracted text from files
    documents = []
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=hours)



#response from s3 client to list objects in the bucket with the given prefix
#basically if there is no files in the bucket it will return empty list and it will exit the code and give the message no files found where ever extract_from_files is called
    response = s3_client.list_objects_v2(Bucket=bucket, Prefix=folder_prefix)
    contents = response.get("Contents")
    if not contents:
        print(f"📂 No files found in {bucket}/{folder_prefix}")
        return []

#now obj is the object in the bucket with the given prefix in this if the key matches the file type we are looking for it will fetch the data from the object
    for obj in contents:
        key = obj["Key"]


#if the key does not end with the file type we are looking for it will continue to the next object in the bucket which is file
#if there is no matching key it return the empty douments list as there is no files to process
        if not key.endswith((".pptx", ".pdf", ".docx")):
            continue


#basically it will get the last modified time of the object in the bucket
# and if the use_time_filter is True it will check if the last modified time is
        last_modified = obj["LastModified"]  # datetime object in UTC

# Time filter for future use, if the last_modified time is older than the cutoff time it will skip the file and if not it will enter in the try block
        if use_time_filter and last_modified < cutoff:
            print(f"⏳ Skipping old file: {key} (LastModified: {last_modified})")
            continue

#now in these try block it will get the object from the bucket and read the data from the object
#and then it will check the file type and extract the text from the file and add it
        try:
            obj_response = s3_client.get_object(Bucket=bucket, Key=key)
            file_bytes = obj_response["Body"].read()

            if not file_bytes:
                print(f"❌ Empty file: {key}")
                continue

            print(f"📝 Processing file: {key} (LastModified: {last_modified})")
            #full text is a variable which will be storing the text extracted from the files and afterwards it will use the chunking method to split the text into chunks 
            full_text = ""
            file_type = key.lower().split(".")[-1]
#in this if block it will check the file type and extract the text from the file
#the shape is used to get the text from the pptx file and if it is a picture it will extract the text from the image using the extract_text_from_image function

            if file_type == "pptx":
                prs = Presentation(io.BytesIO(file_bytes))
                for slide in prs.slides:
                    for shape in slide.shapes:
                        if hasattr(shape, "text") and shape.text.strip():
                            full_text += shape.text + "\n"
                        if shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
                            full_text += extract_text_from_image(shape.image.blob) + "\n"
#in this elif block will check if the file is pdf and if its pdf,it will extract the text from the pdf file using the PdfReader
            elif file_type == "pdf":
                reader = PdfReader(io.BytesIO(file_bytes))
                for page in reader.pages:
                    text = page.extract_text() or ""
                    full_text += text + "\n"
#similarly in this elif block it will check if the file is docx and if its docx,it will extract the text from the docx file using the DocxDocument
            elif file_type == "docx":
                doc = DocxDocument(io.BytesIO(file_bytes))
                full_text = "\n".join([para.text for para in doc.paragraphs if para.text.strip()])
#full text is defined earlier in the code on line 46 and it is used to store the text extracted from the files
#now in this function it will slipt the text into chunks using the RecursiveCharacterTextSplitter a langchain functionality 
            if full_text.strip():
                text_splitter = RecursiveCharacterTextSplitter(
                    chunk_size=1200,
                    chunk_overlap=350
                )

#now the text_splitter will split the full_text into chunks and store it in the chunks variable
                # Split the full text into manageable chunks                
                chunks = text_splitter.split_text(full_text)
#now in this for loop it will iterate over the chunks and add the chunks to the vector store
#and it will also add the metadata to the chunks like file name, chunk index and last
                for i, chunk in enumerate(chunks):
                    metadata = {
                        "file_name": key.split("/")[-1],
                        "chunk_index": i + 1,
                        "file_modified": last_modified.isoformat()
                    }
#this is storing the chunks in the vector store using the add_texts method of the vector store
#and it will also print the chunk and metadata to the console for debugging purpose                    
                    print(f"🔹 Adding chunk to vector store:\n - Chunk: {chunk[:100]}...\n - Metadata: {metadata}")
                    vector_store.add_texts(texts=[chunk], metadatas=[metadata])
#now it will create a Document object from the chunk and metadata and append it to the documents list                    
                    documents.append(Document(page_content=chunk, metadata=metadata))

# If no text was extracted, log a warning
        except Exception as e:
            print(f"❌ Error processing {key}: {e}")
            continue
# If we reach here, it means we successfully processed some files
    print(f"✅ Extracted {len(documents)} new document chunks.")
    return documents

