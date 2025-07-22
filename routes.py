from fastapi import APIRouter, Request, Depends, HTTPException
from models import ChatRequest, ChatResponse
from uuid import uuid4
import datetime
from db import convo_collection, message_collection
from auth_http import verify_basic_auth
from prompt import prompt
from llm_chain import llm
from search import hybrid_search
from vector_store import vector_store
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
    # username: str = Depends(verify_basic_auth)
):
    with lock:
        id_student_course = request.id_student_course

        #  Redundant check for id_student_course
        if not id_student_course:
            raise HTTPException(status_code=400, detail="Missing id_student_course")

        query_input = request.query
        convo_id = getattr(request, "convo_id", None)

        # ✅ Create new conversation if convo_id not provided (first question)
        is_new_conversation = False
        if not convo_id:
            convo_id = str(uuid4())
            is_new_conversation = True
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
        else:
            # ✅ If convo_id provided, ensure it exists
            existing_convo = await convo_collection.find_one({"_id": convo_id})
            if not existing_convo:
                raise HTTPException(status_code=404, detail="Conversation does not exist")

        # ✅ Store user message
        await message_collection.insert_one({
            "convo_id": convo_id,
            "id_student_course": id_student_course,
            "role": "user",
            "message": query_input,
            "timestamp": datetime.datetime.utcnow()
        })

        # ✅ Fetch chat history (excluding current message)
        history_cursor = message_collection.find(
            {"convo_id": convo_id}
        ).sort("timestamp", -1).limit(CHAT_HISTORY_WINDOW)
        messages = await history_cursor.to_list(length=CHAT_HISTORY_WINDOW)
        messages.reverse()

        chat_memory = "\n".join([
            f"{msg['role'].capitalize()}: {msg['message']}" for msg in messages[:-1]
        ])
        logger.info(f"🧠 Chat Memory:\n{chat_memory}")

        full_query = f"{chat_memory}\nUser: {query_input}" if chat_memory else query_input

        # ✅ Hybrid Search & LLM
        docs = hybrid_search(full_query, vector_store, k=10)
        if not docs:
            answer = "Enter your query properly."
        else:
            context_text = "\n\n".join([doc["content"] for doc in docs])
            enhanced_prompt = prompt(context_text, chat_memory, query_input)
            try:
                answer = llm.invoke(enhanced_prompt).content
            except Exception as e:
                answer = f"Sorry, there was an error generating the answer: {e}"

        # ✅ Store assistant message
        await message_collection.insert_one({
            "convo_id": convo_id,
            "id_student_course": id_student_course,
            "role": "assistant",
            "message": answer,
            "timestamp": datetime.datetime.utcnow()
        })

        # ✅ Always return convo_id to the frontend
        return ChatResponse(answer=answer, convo_id=convo_id)

        
@router.get("/chat-history/{id_student_course}/{convo_id}")
async def get_conversation_history(
    id_student_course: str,
    convo_id: str,
    # username: str = Depends(verify_basic_auth)
):
    # Validate conversation ownership
    convo = await convo_collection.find_one({
        "_id": convo_id,
        "id_student_course": id_student_course
    })

    if not convo:
        raise HTTPException(status_code=404, detail="Conversation not found for this user.")

    # Fetch all messages for this convo_id
    messages_cursor = message_collection.find({
        "convo_id": convo_id
    }).sort("timestamp", 1)
    messages = await messages_cursor.to_list(length=None)

    message_pairs = []
    temp_pair = {}

    for msg in messages:
        role = msg["role"]
        timestamp = msg["timestamp"].isoformat()
        text = msg["message"]

        if role == "user":
            temp_pair = {"user": text, "assistant": "", "date": timestamp}
        elif role == "assistant":
            if temp_pair:
                temp_pair["assistant"] = text
                message_pairs.append(temp_pair)
                temp_pair = {}

    if temp_pair:
        message_pairs.append(temp_pair)

    return {
        "userid": id_student_course,
        "convo_id": convo_id,
        "title": convo.get("title", ""),
        "messages": message_pairs
    }



