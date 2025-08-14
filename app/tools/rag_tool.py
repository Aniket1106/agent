import datetime
import logging
import traceback
from fastapi import HTTPException
from app.db.db import message_collection
from app.Utils.prompt import prompt
from app.Utils.llm_chain import llm
from app.Utils.vector_store import init_vector_store
from langchain_core.tools import tool
import json

logger = logging.getLogger(__name__)
logger.setLevel(logging.DEBUG)

CHAT_HISTORY_WINDOW = 4
logger.debug("🔄 Initializing Vector Store for RAG...")
vs = init_vector_store()
retriever = vs.as_retriever(search_type="similarity", search_kwargs={"k": 5})
logger.debug("✅ RAG Vector Store initialized.")

@tool
async def rag(json_params: str) -> str:
    """RAG tool for retrieving relevant documents and generating responses."""
    try:
        params = json.loads(json_params)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON payload for RAG tool.")

    convo_id = params.get("convo_id")
    id_student_course = params.get("id_student_course")
    query_input = (params.get("query_input") or "").strip()

    logger.debug(f"📥 [RAG] Received request | convo_id={convo_id}, id_student_course={id_student_course}, query_input='{query_input}'")

    if not vs:
        logger.error("❌ RAG Vector store not initialized")
        raise HTTPException(status_code=503, detail="Vector store not initialized.")

    if not query_input:
        raise HTTPException(status_code=400, detail="query_input cannot be empty.")

    try:
        # Fetch chat history
        logger.debug("📜 [RAG] Fetching chat history from DB...")
        history_cursor = message_collection.find({"convo_id": convo_id}).sort("timestamp", -1).limit(CHAT_HISTORY_WINDOW)
        messages = await history_cursor.to_list(length=CHAT_HISTORY_WINDOW)
        messages.reverse()
        chat_memory = "\n".join([f"{m['role'].capitalize()}: {m['message']}" for m in messages[:-1]])
        logger.debug(f"📝 [RAG] Chat memory collected:\n{chat_memory}")

        # Vector search
        logger.debug("🔍 [RAG] Searching relevant documents...")
        docs = retriever.get_relevant_documents(query_input)
        logger.debug(f"📄 [RAG] Retrieved {len(docs)} documents from vector store.")

        if not docs:
            logger.warning("⚠️ [RAG] No relevant documents found.")
            answer = "Sorry, no relevant documents found."
        else:
            context_text = "\n\n".join([doc.page_content for doc in docs])
            file_name = docs[0].metadata.get("file_name", "unknown_file")
            logger.debug(f"📂 [RAG] Using file: {file_name}")

            # LLM prompt
            logger.debug("🤖 [RAG] Building LLM prompt...")
            enhanced_prompt = prompt(file_name, context_text, chat_memory, query_input)
            logger.debug(f"🧠 [RAG] Prompt built:\n{enhanced_prompt[:500]}...")

            logger.debug("🚀 [RAG] Sending prompt to LLM...")
            response = await llm.ainvoke(enhanced_prompt)
            answer = getattr(response, "content", str(response))
            logger.debug("✅ [RAG] LLM response received.")

        # Save answer
        logger.debug("💾 [RAG] Saving answer to DB...")
        await message_collection.insert_one({
            "convo_id": convo_id,
            "id_student_course": id_student_course,
            "role": "assistant",
            "message": answer,
            "timestamp": datetime.datetime.utcnow()
        })
        logger.debug("✅ [RAG] Answer saved successfully.")

        return answer

    except Exception as e:
        logger.error("💥 [RAG] Error occurred")
        logger.error(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"RAG error: {e}")
