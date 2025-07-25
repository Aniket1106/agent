from fastapi import APIRouter, Request, Depends, HTTPException
from fastapi.responses import JSONResponse
from pydantic.v1 import JsonError
from app.routers.models import (
    ChatRequest, ChatResponse
    
)
from app.middleware.auth import BearerAuthMiddleware

from uuid import uuid4
import datetime
from app.db.db import convo_collection, message_collection

from app.Utils.prompt import prompt
from app.Utils.llm_chain import llm
from app.Utils.search import hybrid_search
from app.Utils.vector_store import vector_store

import threading
import logging

router = APIRouter()
lock = threading.Lock()
CHAT_HISTORY_WINDOW = 4
logger = logging.getLogger(__name__)

@router.post("/chat", response_model=ChatResponse)
async def unified_chat_endpoint(
    request: ChatRequest,
    fastapi_request: Request,
   
):
  

    with lock:
        id_student_course = request.id_student_course
        if not id_student_course:
            raise JSONResponse(status_code=400, detail="Missing id_student_course")

        query_input = request.query
        convo_id = getattr(request, "convo_id", None)

        # Create new conversation if convo_id is not provided
        if not convo_id:
            convo_id = str(uuid4())
            convo_doc = {
                "_id": convo_id,
                "title": query_input.strip()[:80],
                "created_at": datetime.datetime.utcnow(),
                "id_student_course": request.id_student_course,
                "first_name": request.first_name,
                "last_name": request.last_name,
                "email": request.email,
                "programme_title": request.programme_title,
                "programme_code": request.programme_code
            }
            await convo_collection.insert_one(convo_doc)

        # Validate that the convo belongs to the user
        existing_convo = await convo_collection.find_one({
            "_id": convo_id,
            "id_student_course": id_student_course
        })
        if not existing_convo:
            raise JSONResponse(status_code=404, detail="Conversation does not exist or doesn't belong to this user.")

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

        docs = hybrid_search(full_query, vector_store, k=10)
        if not docs:
            answer = "Sorry, we couldn't understand your query. Please try rephrasing it."
        else:
            context_text = "\n\n".join([doc["content"] for doc in docs])
            enhanced_prompt = prompt(context_text, chat_memory, query_input)
            try:
                
                answer = llm.invoke(enhanced_prompt).content
            except Exception as e:
                logger.exception("LLM generation failed")

                # Handle LLM resource exhaustion (e.g., HTTP 429 or quota errors)
                error_msg = str(e).lower()
                if "429" in error_msg or "rate limit" in error_msg or "quota" in error_msg:
                    answer = "⚠️ 429 Error: LLM resources are currently exhausted. Please try again later or contact the system administrator."
                else:
                    answer = f"❌ An error occurred while generating the answer. Please try again. Error: {e}"

        await message_collection.insert_one({
            "convo_id": convo_id,
            "id_student_course": id_student_course,
            "role": "assistant",
            "message": answer,
            "timestamp": datetime.datetime.utcnow()
        })

        return ChatResponse(answer=answer, convo_id=convo_id)


