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

from fastapi import APIRouter, Request, HTTPException
from app.routers.models import ChatRequest, ChatResponse

from uuid import uuid4
import datetime
import threading
import logging

from app.db.db import convo_collection, message_collection
from app.Utils.prompt import prompt
from app.Utils.llm_chain import llm

from app.Utils.vector_store import init_vector_store

router = APIRouter()  # Initialize the router
lock = threading.Lock()  # Create a lock for thread-safe operations
CHAT_HISTORY_WINDOW = 4#  # Number of messages to keep in chat history for context to LLM
logger = logging.getLogger(__name__)#Bacilly used for checking the logs in docker container

vs= init_vector_store()  # Initialize the vector store
retriever = vs.as_retriever(search_type="similarity", search_kwargs={"k": 5})


@router.post("/chat", response_model=ChatResponse)#create a unified chat endpoint
async def unified_chat_endpoint(request: ChatRequest, fastapi_request: Request):
    with lock:
        id_student_course = request.id_student_course#if not found it will give 401, and found it will proceed with the further processing
        if not id_student_course:
            raise HTTPException(status_code=400, detail="Missing id_student_course")

        query_input = request.query#asking the user to input the query
        convo_id = getattr(request, "convo_id", None)#Gnerate a new conversation ID if not provided

        if not convo_id:#this will be used to store the conversation data if no convo_id is provided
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
        })# Check if the conversation exists for the user if not it will raise 404 error and if it is there it will use that convo_id and store the messages in the message collection
        if not existing_convo:
            raise HTTPException(status_code=404, detail="Conversation not found or access denied.")

        await message_collection.insert_one({
            "convo_id": convo_id,
            "id_student_course": id_student_course,
            "role": "user",
            "message": query_input,
            "timestamp": datetime.datetime.utcnow()
        })#it is used as format to store the messages in the message collection

#history retrieval and context preparation
# Retrieve chat history for context
        history_cursor = message_collection.find(
            {"convo_id": convo_id}
        ).sort("timestamp", -1).limit(CHAT_HISTORY_WINDOW)
        messages = await history_cursor.to_list(length=CHAT_HISTORY_WINDOW)
        messages.reverse()

        chat_memory = "\n".join([
            f"{msg['role'].capitalize()}: {msg['message']}" for msg in messages[:-1]
        ])
        full_query = query_input 

        if not vs:
            raise HTTPException(status_code=503, detail="Vector store is not initialized.")

        docs = retriever.get_relevant_documents(full_query)

        if not docs:
            answer = "Sorry, we couldn't understand your query. Please try rephrasing it."
        else:
            context_text = "\n\n".join([doc.page_content for doc in docs])
            file_name = docs[0].metadata.get("file_name", "unknown_file")

            enhanced_prompt = prompt(file_name, context_text, chat_memory, query_input)

            # Initialize error_msg
            error_msg = "" # Or None, depending on how you want to handle it

            try:
                answer = llm.invoke(enhanced_prompt).content
            except Exception as e:
                logger.exception("LLM generation failed")
                error_msg = str(e).lower()
                
                # Move the error handling into the except block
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

            # If the try block succeeds, 'answer' is set, and the rest of your code runs normally
            await message_collection.insert_one({
                "convo_id": convo_id,
                "id_student_course": id_student_course,
                "role": "assistant",
                "message": answer,
                "timestamp": datetime.datetime.utcnow()
            })

            return ChatResponse(answer=answer, convo_id=convo_id)