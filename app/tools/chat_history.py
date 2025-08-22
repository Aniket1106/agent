from asyncio.log import logger
from app.db.db import message_collection, memory_collection
from app.Utils.llm_chain import llm
from langchain_core.messages import HumanMessage
import asyncio

# ----------------------------
# Existing summarization and chunk functions
# ----------------------------
async def summarize_chunks(chunks, existing_summary=""):
    combined_summary = existing_summary
    for idx, chunk in enumerate(chunks):
        if "User:" not in chunk or "Assistant:" not in chunk:
            continue

        prompt_text = f"""
Summarize the following conversation chunk into **concise bullet points** (~1-2 lines each):
- Include only essential entities, AWS services, commands, and actions.
- Merge with the existing summary, preserving context.
- Avoid unnecessary words, keep it minimal for LLM token efficiency.

Chunk:
{chunk}

Existing Summary:
{combined_summary}

Return the updated summary strictly in bullet-point format.
"""
        try:
            response = await llm.agenerate([[HumanMessage(content=prompt_text)]])
            new_summary = response.generations[0][0].text.strip()
            if new_summary:
                combined_summary = new_summary
            else:
                logger.warning(f"⚠️ Chunk {idx+1} returned empty summary.")
        except Exception as e:
            logger.error(f"❌ Error summarizing Chunk {idx+1}: {e}")

    return combined_summary

def build_chunks(messages, chunk_size, overlap):
    chunks, i = [], 0
    while i < len(messages):
        chunk_msgs = messages[i:i + chunk_size]
        chunk_text = "\n".join([f"{m['role'].capitalize()}: {m['message']}" for m in chunk_msgs])
        chunks.append(chunk_text)
        i += max(1, chunk_size - overlap)
    return chunks

# ----------------------------
# Existing build_chat_memory function
# ----------------------------
CONVERSATION_SUMMARY_THRESHOLD = 10  # number of Q&A before summarizing

async def build_chat_memory(convo_id: str, chunk_size: int = 10, recent_window: int = 10, overlap: int = 2):
    cursor = message_collection.find({"convo_id": convo_id}).sort("timestamp", 1)
    messages = await cursor.to_list(length=None)

    if not messages:
        return {"summary": "", "recent": "", "last_topic": "Unknown"}

    latest_timestamp = messages[-1]["timestamp"]
    last_memory = await memory_collection.find_one({"convo_id": convo_id})
    summary = last_memory.get("summary", "") if last_memory else ""
    last_processed_ts = last_memory.get("last_timestamp") if last_memory else None

    # Filter new messages since last summary
    new_msgs = [m for m in messages if last_processed_ts is None or m["timestamp"] > last_processed_ts]

    # Count total Q&A pairs
    total_qa = len(messages) // 2  # approx: each pair = user + assistant

    # Only summarize if enough Q&A pairs
    if total_qa >= CONVERSATION_SUMMARY_THRESHOLD and new_msgs:
        chunks = build_chunks(new_msgs, chunk_size, overlap)
        summary = await summarize_chunks(chunks, existing_summary=summary)

    # Recent messages: keep the last 'recent_window' messages for context
    recent_msgs = messages[-recent_window:] if len(messages) >= recent_window else messages
    recent_dialogue = "\n".join([f" {m['role'].capitalize()}: {m['message']}" for m in recent_msgs])

    # Last mentioned topic extraction
    last_topic = "Unknown"
    try:
        dialogue_text = "\n".join([f"{m['role'].capitalize()}: {m['message']}" for m in recent_msgs])
        topic_prompt = f"""
From the following recent dialogue, extract the **last mentioned AWS service or technical topic**.
If nothing relevant is found, return "Unknown".

Dialogue:
{dialogue_text}
"""
        response = await llm.agenerate([[HumanMessage(content=topic_prompt)]])
        last_topic = response.generations[0][0].text.strip()
    except Exception as e:
        logger.error(f"❌ Error extracting last topic: {e}")

    # Update memory in MongoDB
    try:
        await memory_collection.update_one(
            {"convo_id": convo_id},
            {"$set": {
                "summary": summary,
                "recent": recent_dialogue,
                "last_topic": last_topic,
                "last_timestamp": latest_timestamp
            }},
            upsert=True
        )
    except Exception as e:
        logger.error(f"❌ Memory update failed for convo_id {convo_id}: {e}")

    return {"summary": summary, "recent": recent_dialogue, "last_topic": last_topic}


# ----------------------------
# NEW: Background memory update wrapper
# ----------------------------
def trigger_background_memory_update(convo_id: str):
    """
    Fire-and-forget chat memory update.
    Can be called from RAG or anywhere without blocking main flow.
    """
    async def _update():
        try:
            await build_chat_memory(convo_id)
            logger.info(f"✅ Background chat memory updated for convo_id {convo_id}")
        except Exception as e:
            logger.error(f"❌ Background chat memory update failed: {e}")

    asyncio.create_task(_update())
