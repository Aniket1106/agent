from asyncio.log import logger
import os
from app.db.db import message_collection
from app.Utils.llm_chain import llm  # your LLM instance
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


async def build_chat_memory(convo_id: str, chunk_size: int = 5, recent_window: int = 20, overlap: int = 2):
    """
    Build chat memory with full context:
    - Summarizes old messages in overlapping chunks using LLM.
    - Keeps the last `recent_window` messages in full dialogue style.
    - Extracts the last mentioned topic for resolving follow-ups.
    Returns a dict with {summary, recent, last_topic}.
    """

    # Fetch all messages sorted by timestamp
    cursor = message_collection.find({"convo_id": convo_id}).sort("timestamp", 1)
    messages = await cursor.to_list(length=None)

    if not messages:
        return {"summary": "No conversation history.", "recent": "", "last_topic": "Unknown"}

    # Split old and recent messages
    old_msgs = messages[:-recent_window] if len(messages) > recent_window else []
    recent_msgs = messages[-recent_window:]

    # --- Sliding window summarization of old messages ---
    summary = ""
    if old_msgs:
        chunks = []
        i = 0
        while i < len(old_msgs):
            chunk_msgs = old_msgs[i:i+chunk_size]
            chunk_text = "\n".join([f"{m['role'].capitalize()}: {m['message']}" for m in chunk_msgs])
            chunks.append(chunk_text)
            i += chunk_size - overlap if (i + chunk_size - overlap) > i else chunk_size

        # Generate combined summary using LLM
        summary = await summarize_chunks(chunks)
        summary = f"Conversation Summary:\n{summary}"

    # --- Dialogue style for recent messages ---
    recent_dialogue = "\n".join(
        [f"[{m['timestamp']}] {m['role'].capitalize()}: {m['message']}" for m in recent_msgs]
    )

    # --- Extract last mentioned topic ---
    last_topic = await extract_last_topic(recent_dialogue)

    logger.info(f"Chat memory for convo_id {convo_id} built successfully.")
    logger.debug(f"Summary: {summary}")
    logger.debug(f"Recent: {recent_dialogue}")
    logger.debug(f"Last topic: {last_topic}")

    print(f"Chat memory for convo_id {convo_id} built successfully: {summary}, "
          f"{recent_dialogue}, "
          f"{last_topic}")

    return {
        "summary": summary or "No long-term summary available.",
        "recent": recent_dialogue or "No recent messages.",
        "last_topic": last_topic or "Unknown"
    }
