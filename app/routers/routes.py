from fastapi import APIRouter, HTTPException
from app.routers.models import ChatRequest, ChatResponse, State, Message
from uuid import uuid4
import datetime
import logging
from app.db.db import convo_collection, message_collection
from app.tools.Agent_tool import app  # LangGraph app

from langchain_core.messages import HumanMessage, AIMessage
router = APIRouter()
logger = logging.getLogger(__name__)

@router.post("/chat", response_model=ChatResponse)
async def unified_chat_endpoint(request: ChatRequest):
    id_student_course = request.id_student_course
    if not id_student_course:
        raise HTTPException(status_code=400, detail="Missing id_student_course")

    query_input = request.query.strip()
    if not query_input:
        raise HTTPException(status_code=400, detail="Query cannot be empty")

    convo_id = getattr(request, "convo_id", None)

    # Create new conversation if none exists
    if not convo_id:
        convo_id = str(uuid4())
        convo_doc = {
            "_id": convo_id,
            "title": query_input[:80],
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

    # Validate existing conversation
    existing_convo = await convo_collection.find_one({
        "_id": convo_id,
        "id_student_course": id_student_course
    })
    if not existing_convo:
        raise HTTPException(status_code=404, detail="Conversation not found or access denied.")

    # Save user message
    await message_collection.insert_one({
        "convo_id": convo_id,
        "id_student_course": id_student_course,
        "role": "user",
        "message": query_input,
        "timestamp": datetime.datetime.utcnow()
    })

    # Prepare state for LangGraph agent
    state: State = {
        "messages": [HumanMessage(content=query_input)],
        "convo_id": convo_id,
        "id_student_course": id_student_course
    }

    try:
        # Execute LangGraph workflow
        final_state = await app.ainvoke(state)

        # If final_state is a StateGraph state object
        if hasattr(final_state, "state"):
            final_state_dict = final_state.state
        else:
            final_state_dict = final_state

        # Extract tool_result and routing_decision
        tool_result = final_state_dict.get("tool_result", None)
        agent = final_state_dict.get("routing_decision", None)

        # Aggregate AIMessage content for immediate response
        messages = final_state_dict.get("messages", [])
        answer_texts = []
        for msg in messages:
            if isinstance(msg, AIMessage) and hasattr(msg, "content"):
                answer_texts.append(msg.content)
        answer = "\n".join(answer_texts).strip()

        # Fallback to tool_result if AI messages are empty
        if not answer and tool_result:
            answer = str(tool_result)

    except Exception as e:
        logger.exception("❌ Error in LangGraph workflow")
        raise HTTPException(status_code=500, detail="Agent routing failed.")

    if not answer:
        logger.warning("⚠️ Empty response from LangGraph workflow")
        answer = "Sorry, I couldn't understand that. Please try again."

    logger.info(f"📤 Final chatbot answer (agent={agent}): {answer}")
    return ChatResponse(answer=answer, convo_id=convo_id)

        
