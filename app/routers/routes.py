from fastapi import APIRouter, Request, HTTPException
from app.routers.models import ChatRequest, ChatResponse

from uuid import uuid4
import datetime
import threading
import logging

from app.db.db import convo_collection, message_collection
from app.Utils.prompt import prompt
from app.Utils.llm_chain import llm
from app.Utils.search import hybrid_search
from app.Utils.vector_store import init_vector_store  # renamed function

router = APIRouter()
lock = threading.Lock()
CHAT_HISTORY_WINDOW = 4
logger = logging.getLogger(__name__)

# Initialize vector store once on module load
vs = init_vector_store()
print(f"Vector store initialized: {vs}")

@router.post("/chat", response_model=ChatResponse)
async def unified_chat_endpoint(request: ChatRequest, fastapi_request: Request):
    with lock:
        id_student_course = request.id_student_course
        if not id_student_course:
            raise HTTPException(status_code=400, detail="Missing id_student_course")

        query_input = request.query
        convo_id = getattr(request, "convo_id", None)

        if not convo_id:
            convo_id = str(uuid4())
            convo_doc = {
                "_id": convo_id,
                "title": query_input.strip()[:80],
                "created_at": datetime.datetime.utcnow(),
                "id_student_course": id_student_course,
                "first_name": request.first_name,
                "last_name": request.last_name,
                "email": request.email,
                "programme_title": request.programme_title,
                "programme_code": request.programme_code
            }
            await convo_collection.insert_one(convo_doc)

        existing_convo = await convo_collection.find_one({
            "_id": convo_id,
            "id_student_course": id_student_course
        })
        if not existing_convo:
            raise HTTPException(status_code=404, detail="Conversation not found or access denied.")

        await message_collection.insert_one({
            "convo_id": convo_id,
            "id_student_course": id_student_course,
            "role": "user",
            "message": query_input,
            "timestamp": datetime.datetime.utcnow()
        })

        history_cursor = message_collection.find(
            {"convo_id": convo_id}
        ).sort("timestamp", -1).limit(CHAT_HISTORY_WINDOW)
        messages = await history_cursor.to_list(length=CHAT_HISTORY_WINDOW)
        messages.reverse()

        chat_memory = "\n".join([
            f"{msg['role'].capitalize()}: {msg['message']}" for msg in messages[:-1]
        ])
        full_query = f"{chat_memory}\nUser: {query_input}" if chat_memory else query_input

        if not vs:
            raise HTTPException(status_code=503, detail="Vector store is not initialized.")

        docs = hybrid_search(full_query, vs, k=10)

        if not docs:
            answer = "Sorry, we couldn't understand your query. Please try rephrasing it."
        else:
            context_text = "\n\n".join([doc["content"] for doc in docs])
            enhanced_prompt = prompt(context_text, chat_memory, query_input)

            try:
                answer = llm.invoke(enhanced_prompt).content
            except Exception as e:
                logger.exception("LLM generation failed")
                error_msg = str(e).lower()
                if "429" in error_msg or "rate limit" in error_msg or "quota" in error_msg:
                    raise HTTPException(
                        status_code=503,
                        detail="⚠️ LLM resources are currently exhausted. Please try again later."
                    )
                else:
                    raise HTTPException(
                        status_code=500,
                        detail=f"❌ An error occurred while generating the answer. Error: {e}"
                    )

        await message_collection.insert_one({
            "convo_id": convo_id,
            "id_student_course": id_student_course,
            "role": "assistant",
            "message": answer,
            "timestamp": datetime.datetime.utcnow()
        })

        return ChatResponse(answer=answer, convo_id=convo_id)
