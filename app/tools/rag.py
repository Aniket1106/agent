import datetime
import logging
from fastapi import HTTPException
from app.db.db import message_collection
from app.Utils.prompt import prompt
from app.Utils.llm_chain import llm
from app.Utils.vector_store import init_vector_store
from langchain_core.tools import tool

logger = logging.getLogger(__name__)
CHAT_HISTORY_WINDOW = 4

vs = init_vector_store()
retriever = vs.as_retriever(search_type="similarity", search_kwargs={"k": 5})

@tool
async def rag(convo_id: str, id_student_course: str, query_input: str) -> str:
    """RAG agent to handle questions about course topics using vector store."""
    
    logger.info("📥 RAG agent called")
    logger.info(f"convo_id: {convo_id}, id_student_course: {id_student_course}, query_input: {query_input}")

    if not vs:
        logger.error("❌ Vector store not initialized")
        raise HTTPException(status_code=503, detail="Vector store not initialized.")

    try:
        history_cursor = message_collection.find(
            {"convo_id": convo_id}
        ).sort("timestamp", -1).limit(CHAT_HISTORY_WINDOW)
        messages = await history_cursor.to_list(length=CHAT_HISTORY_WINDOW)
        messages.reverse()
        chat_memory = "\n".join([f"{msg['role'].capitalize()}: {msg['message']}" for msg in messages[:-1]])

        logger.info("🔍 Fetching relevant documents from vector store...")
        docs = retriever.get_relevant_documents(query_input)
        logger.info(f"📄 Retrieved {len(docs)} relevant documents")

        if not docs:
            return "Sorry, we couldn't find anything useful. Try rephrasing your question."

        context_text = "\n\n".join([doc.page_content for doc in docs])
        file_name = docs[0].metadata.get("file_name", "unknown_file")

        enhanced_prompt = prompt(file_name, context_text, chat_memory, query_input)
        logger.info("🧠 Sending enhanced prompt to LLM")

        response = await llm.ainvoke(enhanced_prompt)
        answer = response.content if hasattr(response, "content") else str(response)
        logger.info("✅ LLM response received")

        await message_collection.insert_one({
            "convo_id": convo_id,
            "id_student_course": id_student_course,
            "role": "assistant",
            "message": answer,
            "timestamp": datetime.datetime.utcnow()
        })

        return answer

    except Exception as e:
        logger.exception("❌ RAG agent failed")
        if "429" in str(e).lower():
            raise HTTPException(status_code=503, detail="LLM rate limit exceeded.")
        raise HTTPException(status_code=500, detail=f"RAG error: {e}")
