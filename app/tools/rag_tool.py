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
import datetime



logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)
today_date = datetime.date.today()
logger.debug(today_date)
CHAT_HISTORY_WINDOW = 4

vs = init_vector_store()
if not vs:
    logger.error("❌ RAG Vector store initialization failed.")
    raise HTTPException(status_code=503, detail="Vector store not initialized.")
retriever = vs.as_retriever(search_type="similarity", search_kwargs={"k": 5})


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

    if not vs:
        logger.error("❌ RAG Vector store not initialized")
        raise HTTPException(status_code=503, detail="Vector store not initialized.")

    if not query_input:
        logger.warning("⚠️ Empty query_input for RAG tool")
        raise HTTPException(status_code=400, detail="query_input cannot be empty.")

    try:
        # Fetch chat history
        
        history_cursor = message_collection.find({"convo_id": convo_id}).sort("timestamp", -1).limit(CHAT_HISTORY_WINDOW)
        messages = await history_cursor.to_list(length=CHAT_HISTORY_WINDOW)
        messages.reverse()
        chat_memory = "\n".join([f"{m['role'].capitalize()}: {m['message']}" for m in messages[:-1]])
        

        # Vector search
     
        docs = retriever.get_relevant_documents(query_input)
        if not docs:
            logger.warning("⚠️ [RAG] No relevant documents found.")
            answer = "Sorry, no relevant documents found."
        else:
            context_text = "\n\n".join([doc.page_content for doc in docs])
            file_name = docs[0].metadata.get("file_name", "unknown_file")
            

            # LLM prompt
            
            enhanced_prompt = prompt(file_name, context_text, chat_memory, query_input)
            

           
            response = await llm.ainvoke(enhanced_prompt)
            answer = getattr(response, "content", str(response))
            if not answer:
                logger.warning("⚠️ [RAG] LLM response is empty.")

        # Save answer
        
        await message_collection.insert_one({
            "convo_id": convo_id,
            "id_student_course": id_student_course,
            "role": "assistant",
            "message": answer,
            "timestamp": datetime.datetime.utcnow()
        })
        

        return answer

    except Exception as e:
        logger.error("💥 [RAG] Error occurred")
        logger.error(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"RAG error: {e}")
