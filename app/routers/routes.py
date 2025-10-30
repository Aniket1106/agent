from fastapi import APIRouter, HTTPException
from app.routers.models import ChatRequest, ChatResponse
from uuid import uuid4
import datetime
import logging
# from app.db.db import convo_collection, message_collection
from app.Utils.couchbase_db import convo_collection,message_collection
from app.tools.Agent_tool import run_agent  # agent handles MCP
import json
from couchbase.exceptions import CouchbaseException
from datetime import datetime
import uuid

router = APIRouter()
logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.DEBUG)  # enable debug logging

@router.post("/chat", response_model=ChatResponse)
async def unified_chat_endpoint(request: ChatRequest):
    if not request.id_student_course:
        raise HTTPException(status_code=400, detail="Missing id_student_course")

    query_input = request.query.strip()
    if not query_input:
        raise HTTPException(status_code=400, detail="Query cannot be empty")

    convo_id = request.convo_id or str(uuid4())

    # Save conversation if new
    
    try:
        # If no conversation ID exists, create a new conversation document
        if not request.convo_id:
            convo_id = str(uuid.uuid4())  # Generate a unique ID for the conversation

            convo_doc = {
                "convo_id": convo_id,
                "title": query_input[:80],
                "created_at": datetime.utcnow().isoformat(),
                "id_student_course": request.id_student_course,
                "first_name": request.first_name,
                "last_name": request.last_name,
                "email": request.email,
                "programme_title": request.programme_title,
                "programme_code": request.programme_code
            }

            # Insert conversation document
            convo_collection.insert(convo_id, convo_doc)
            logger.debug(f"🆕 Conversation created with ID: {convo_id}")

        # Save user message
        user_doc_id = str(uuid.uuid4())  # unique message ID

        user_message = {
            "convo_id": convo_id,
            "id_student_course": request.id_student_course,
            "role": "user",
            "message": query_input,
            "timestamp": datetime.utcnow().isoformat()
        }

        message_collection.insert(user_doc_id, user_message)
        logger.debug(f"💬 User message saved: {query_input}")

    except CouchbaseException as e:
        logger.error(f"❌ Couchbase insert failed: {e}")
        raise

    # Run agent
    try:
        result = await run_agent(request.query.strip(), convo_id, request.id_student_course)

        if isinstance(result, dict):
            answer = str(result.get("answer", ""))
            coaching_sessions = result.get("coaching_sessions", [])
            logger.info(f"result from route coaching_sessions: {coaching_sessions}")
        else:
            answer = str(result)
            coaching_sessions = []

    except Exception as e:
        logger.exception("❌ Error while running agent")
        raise HTTPException(status_code=500, detail=str(e))

    return {
        "convo_id": convo_id,
        "id_student_course": request.id_student_course,
        "answer": answer,
        "coaching_sessions": coaching_sessions
    }
