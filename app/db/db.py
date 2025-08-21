from motor.motor_asyncio import AsyncIOMotorClient
import os
from dotenv import load_dotenv

load_dotenv()

MONGODB_URI = os.getenv("MONGODB_URI")
MONGODB_DB = os.getenv("MONGODB_DB")


mongo_client = AsyncIOMotorClient(MONGODB_URI)
mongo_db = mongo_client[MONGODB_DB]

# Existing collections
convo_collection = mongo_db["conversations"]        # Stores conversation metadata
message_collection = mongo_db["conversation_messages"]  # Stores all user messages

# ✅ New collection for incremental summaries / chat memory
memory_collection = mongo_db["chat_context"]  

async def startup_db():
    try:
        await mongo_db.command("ping")
        print("✅ MongoDB connected successfully.")
    except Exception as e:
        print(f"❌ MongoDB connection failed: {e}")
        raise
