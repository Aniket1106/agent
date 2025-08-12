import os
from dotenv import load_dotenv
from datetime import datetime

from langchain_pinecone import PineconeVectorStore
from app.Utils.llm_chain import embedding_model  # <-- Import your Gemini embedding model here

# ✅ Load environment variables
load_dotenv()

index_name = os.getenv("PINECONE_INDEX_NAME")

print("📦 Connecting to Pinecone...")
vectorstore = PineconeVectorStore.from_existing_index(
    index_name=index_name,
    embedding=embedding_model,
    
)

print("📊 Pinecone index connected. Fetching vector metadata...\n")

# ✅ Fetch some sample docs (adjust 'k' if needed)
try:
    sample_docs = vectorstore.similarity_search("random", k=500)
except Exception as e:
    print(f"❌ Failed to fetch test docs:\n{e}")
    sample_docs = []

# ✅ Get unique files and latest file by timestamp
file_set = set()
latest_file = None
latest_time = None

for doc in sample_docs:
    metadata = doc.metadata
    file_name = metadata.get("file_name")
    modified_str = metadata.get("file_modified")

    if file_name:
        file_set.add(file_name)

        try:
            modified_time = (
                datetime.strptime(modified_str, "%Y-%m-%d %H:%M:%S")
                if isinstance(modified_str, str)
                else modified_str
            )
            if not latest_time or modified_time > latest_time:
                latest_time = modified_time
                latest_file = file_name
        except Exception:
            continue

# ✅ Print results
print("📂 All unique files found in vectorstore:")
if file_set:
    for f in sorted(file_set):
        print("   -", f)
else:
    print("⚠️ No file metadata found in documents.")

print("\n🆕 Latest uploaded file:")
if latest_file:
    print("   →", latest_file, "| modified at:", latest_time)
else:
    print("⚠️ No timestamp metadata found.")
