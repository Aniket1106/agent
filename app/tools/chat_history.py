from asyncio.log import logger
from datetime import datetime
from app.db.db import message_collection, memory_collection  # ✅ add memory_collection for summaries
from app.Utils.llm_chain import llm
from langchain_core.messages import HumanMessage


async def summarize_chunks(chunks, existing_summary=""):
    """
    Summarize multiple text chunks progressively using LLM.
    Returns a single combined summary.
    """
    combined_summary = existing_summary
    for chunk in chunks:
        prompt = f"""
Summarize the following conversation chunk while preserving:
- Entities (e.g., AWS services, student/course names)
- Open questions asked
- Key technical details

Chunk:
{chunk}

Existing Summary:
{combined_summary}

Return a concise updated summary:
"""
        response = await llm.agenerate([[HumanMessage(content=prompt)]])
        combined_summary = response.generations[0][0].text.strip()
    return combined_summary


async def extract_last_topic(dialogue: str) -> str:
    """
    Extract the last mentioned AWS service or key topic from recent dialogue.
    """
    if not dialogue.strip():
        return "Unknown"
    
    prompt = f"""
From the following recent dialogue, extract the **last mentioned AWS service or technical topic**.
If nothing relevant is found, return "Unknown".

Dialogue:
{dialogue}
"""
    response = await llm.agenerate([[HumanMessage(content=prompt)]])
    return response.generations[0][0].text.strip()


def build_chunks(messages, chunk_size, overlap):
    """Helper to split messages into overlapping chunks of text"""
    chunks, i = [], 0
    while i < len(messages):
        chunk_msgs = messages[i:i+chunk_size]
        chunk_text = "\n".join([f"{m['role'].capitalize()}: {m['message']}" for m in chunk_msgs])
        chunks.append(chunk_text)
        i += chunk_size - overlap if (i + chunk_size - overlap) > i else chunk_size
    return chunks


async def build_chat_memory(convo_id: str, chunk_size: int = 5, recent_window: int = 5, overlap: int = 2):
    """
    Build chat memory with incremental summarization:
    - Reuses last stored summary from memory_collection
    - Only summarizes new messages since last update
    - Keeps last `recent_window` messages in dialogue style
    - Extracts last mentioned topic
    """

    # Fetch all messages sorted by timestamp
    cursor = message_collection.find({"convo_id": convo_id}).sort("timestamp", 1)
    messages = await cursor.to_list(length=None)

    if not messages:
        return {"summary": "No conversation history.", "recent": "", "last_topic": "Unknown"}

    latest_timestamp = messages[-1]["timestamp"]

    # --- Check if memory already exists ---
    last_memory = await memory_collection.find_one({"convo_id": convo_id})
    summary = ""
    last_processed_ts = None

    if last_memory:
        summary = last_memory.get("summary", "")
        last_processed_ts = last_memory.get("last_timestamp")

    # --- Select messages that need summarization ---
    old_msgs = messages[:-recent_window] if len(messages) > recent_window else []
    if last_processed_ts:
        old_msgs = [m for m in old_msgs if m["timestamp"] > last_processed_ts]

    # --- Incremental summarization ---
    # --- Incremental summarization + memory storage ---
    if old_msgs:
        chunks = build_chunks(old_msgs, chunk_size, overlap)
        summary = await summarize_chunks(chunks, existing_summary=summary)
        summary = f"Conversation Summary:\n{summary}"

    # Always store memory, even if no old_msgs
    try:
        await memory_collection.update_one(
            {"convo_id": convo_id},
            {"$set": {"summary": summary or "No long-term summary available.",
                    "last_timestamp": latest_timestamp}},
            upsert=True
        )
        print(f"✅ Memory updated for convo_id {convo_id}")
    except Exception as e:
        print(f"❌ Memory update failed for convo_id {convo_id}: {e}")
    else:
        # Use existing summary if no new old messages
        summary = summary or "No long-term summary available."

    # --- Dialogue style for recent messages ---
    recent_msgs = messages[-recent_window:]
    recent_dialogue = "\n".join(
        [f"[{m['timestamp']}] {m['role'].capitalize()}: {m['message']}" for m in recent_msgs]
    )

    # --- Extract last mentioned topic ---
    last_topic = await extract_last_topic(recent_dialogue)

    return {
        "summary": summary,
        "recent": recent_dialogue or "No recent messages.",
        "last_topic": last_topic or "Unknown"
    }
