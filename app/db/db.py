from motor.motor_asyncio import AsyncIOMotorClient
import os
from dotenv import load_dotenv

load_dotenv()

MONGODB_URI = os.getenv("MONGODB_URI")
MONGODB_DB = os.getenv("MONGODB_DB")

mongo_client = AsyncIOMotorClient(MONGODB_URI) # From the environment variable
mongo_db = mongo_client[MONGODB_DB]# # From the environment variable

convo_collection = mongo_db["conversations"]#This will be used to store conversation data
message_collection = mongo_db["conversation_messages"]#This will be used to store user data

async def startup_db():
    try:
        await mongo_db.command("ping")
        print("✅ MongoDB connected successfully.")
    except Exception as e:
        print(f"❌ MongoDB connection failed: {e}")
        raise
