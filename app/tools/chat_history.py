import os 
from app.db.db import message_collection


async def get_chat_history(convo_id: str):
    CHAT_HISTORY_WINDOW = 4
    history_cursor = message_collection.find({"convo_id": convo_id}).sort("timestamp", -1).limit(CHAT_HISTORY_WINDOW)
    messages = await history_cursor.to_list(length=CHAT_HISTORY_WINDOW)
    messages.reverse()
    chat_memory = "\n".join([f"{m['role'].capitalize()}: {m['message']}" for m in messages[:-1]])

    return chat_memory  

    # Placeholder for fetching chat history from a database or file
 