import os
import motor.motor_asyncio as AsyncIOMotorClient
import json
from dotenv import load_dotenv
load_dotenv()

#i want to create a agent that connects to mongo based on user queries and return data
async def mongo_data(convo_id: str, id_student_course: str, query_input: str) -> str:
    """MongoDB agent to handle queries based on natural language input."""
    
    MONGO_URI = os.getenv("MONGO_URI")
    MONGO_DB = os.getenv("MONGO_DB")
    MONGO_COLLECTION = os.getenv("MONGO_COLLECTION")

    client = AsyncIOMotorClient(MONGO_URI)
    db = client[MONGO_DB]
    collection = db[MONGO_COLLECTION]

    # Convert NL question to MongoDB query
    mongo_query = {
        "query": query_input  # This is a placeholder; actual conversion logic needed
    }

    cursor = collection.find(mongo_query)
    results = await cursor.to_list(length=100)  # Fetch up to 100 documents

    if not results:
        return "No results found."

    # Create a human-readable summary
    preview = {
        "count": len(results),
        "sample": results[:5]  # Show first 5 results as sample
    }

    return json.dumps(preview)  # Return as JSON string for readability

