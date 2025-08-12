from fastapi import APIRouter, Request, HTTPException
from app.routers.models import ChatRequest, ChatResponse
from uuid import uuid4
import datetime
import threading
import logging
from app.db.db import convo_collection, message_collection
from app.tools.Agent_tool import router_agent

router = APIRouter()
lock = threading.Lock()
logger = logging.getLogger(__name__)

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
            logger.info(f"🆕 New conversation started: {convo_id}")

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

        try:
            params = {
                "convo_id": convo_id,
                "id_student_course": id_student_course,
                "query_input": query_input
            }
            result = await router_agent.ainvoke(params)

            answer = result["answer"]
            agent = result["agent"]
        except Exception as e:
            logger.exception("❌ Error in router_agent")
            raise HTTPException(status_code=500, detail="Agent routing failed.")


        if not answer:
            logger.warning("⚠️ Empty response from router_agent")
            answer = "Sorry, I couldn't understand that. Please try again."

        logger.info(f"📤 Final chatbot answer (agent={agent}): {answer}")
        return ChatResponse(answer=answer, convo_id=convo_id)
