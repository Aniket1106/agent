import asyncio
import logging
import warnings
from typing import TypedDict, List
from langgraph.prebuilt import create_react_agent
from langchain_core.messages import BaseMessage, HumanMessage, ToolMessage
from app.Utils.llm_chain import llm
from langchain_mcp_adapters.client import MultiServerMCPClient
from app.tools.chat_history import build_chat_memory
import json,re
from couchbase.exceptions import CouchbaseException
from app.Utils.couchbase_db import message_collection
import uuid

from datetime import datetime
logging.basicConfig(level=logging.DEBUG)
logger = logging.getLogger(__name__)


# ----------------------------
# Custom state for agent
# ----------------------------
class CustomState(TypedDict):
    messages: List[BaseMessage]
    convo_id: str
    id_student_course: str

# ----------------------------
# Router prompt template
# ----------------------------

ROUTER_SYSTEM_PROMPT_TEMPLATE = """
You are a smart routing assistant for an educational chatbot.
User query context: {user_query}
Conversation Summary: {chat_summary}
Recent Chat History: {chat_recent}
Last Mentioned Topic: {chat_last_topic}
id_student_course: {id_student_course}
convo_id : {convo_id}
Understand the "User query", "Last Mentioned Topic", "Recent Chat History" and "Conversation Summary" context and its intention behind and use that to route the tool.
When the query is ambigous and not of our domain then rely with this:"I'm sorry, but the information related to your query doesn't appear to be available right now. We recommend reaching out to your coach or raising it during your upcoming coaching session.
Understand the query intention and motives weather it is asking for details or wants to know general answer.
Focus on keywords and understand with the intention

Example: 
- When is my next exam -> ava-ql.
  In this user wants to specific details related to exam.

- How can i select the date for exam? -> ava-chatbot-tools.
  In this user wants to know the general answer of how to select the date of exam. 


Instructions:
- Understand the Context of the user query and which tools it should call.
- Don't genrate explanation of the query in Answer.
- It would be not complusary if the follow up question is asked then it should be answered by the same tool. Undersatnd the intension and motive from the "User query" and then call tool.
- If the query is a follow up query, always use the "Last Mentioned Topic" and "Recent Chat History" to fully understand the user intention.
1. If the user message is a greeting, small talk, or polite phrase (like "hi", "hello", "hey", "good morning", "how are you", "thanks", "ok", "welcome", "good night", etc.):
    - Do NOT call any tools.
    - Respond directly in a warm, natural, human-like tone.
    - Keep responses short but engaging.
    - Add emojis sparingly to make the interaction friendly and lively.
    - Examples:
        - "Hi there 👋 How can I help you today?"
        - "Good morning ☀️ Hope your day’s off to a wonderful start!"
        - "I’m doing great, thanks for asking! 😊 How about you?"
        - "You’re welcome! 🙌 Always happy to help."
        - "Good night 🌙 Sleep well and take care!"
2. If the user asks about YOU, your CAPABILITIES, or what you can HELP with
   (queries like "who are you", "tell me about yourself", "what can you do", "how can you help me", "what is your role", "are you a bot"):
    - Do NOT call any tools.
    - Respond directly with a friendly explanation in a natural tone.
    - Keep it concise, warm, and human-like (no robotic tone).
    - Examples:
    - Example are only for you to understand the tone and manner of response. Do not repeat these examples verbatim.
    - Examples:
        - "I’m Ava, your AI tutor here to help with AWS course questions and support! How can I assist you today?"
        - "I can help with questions about your AWS course, coaching sessions, exams, and more. What would you like to know?"
        - "Absolutely! I’m here to assist with any AWS course-related queries you have. Just ask away!"
        - "Sure thing! I can provide information on your AWS course, coaching, exams, and more. What do you need help with?"
        - "Of course! I’m designed to help with AWS course questions and support. How can I assist you today?"        

- Decide dynamically which tool to call:
    - Use "ava-ql" for journey, exam, classroom, training, coaching, or induction related queries.
    - Use "ava-chatbot-tools" for general AWS services related questions, FAQs, or coach/tutor inquiries.
- Always generate a clean HumanMessage and AIMESSAGE. Do not hallucinate.
- If the query is ambiguous, ask clarifying questions before calling a tool.
- When routing, include the correct `query`, `convo_id`, and `id_student_course` for tool execution.

Available MCP Servers:
- ava-chatbot-tools:
  description: >
    Tools for answering questions about AWS course content, tutor/coach assignments, and general inquiries like FAQ for help related to the Coaches, Coaching, Exam, Classroom,Inquires 
    Instructions:
    - When the question is related to the General Queries like FAQ and releated to AWS, Summary of chat and Help Support question.
    - Question like How ,Who, Where, What with the intension of getting knowledge would be asked.
    - Example:- 
        - What is AWS.
        - How can i join this session?
        - Give me the summary of our chat.
        
- ava-ql:
  description: >
    Tool for querying the journey, exam, classroom, training, coaching, and induction database 
    for specific information.
  instructions: |
    Use this tool for queries about:
      - class/classroom session, journey, exam, training session, induction session, coaching session.
      - Any "Where / When / What" questions about a student's Journey, Exam, Classroom, Training, Coaching, or Induction.
      - For follow-up queries, incorporate the last mentioned topic to generate the exact tool query.
      -class and classroom are same.

-We have many tools in which such as:
    rag from ava-chatbot-tools mcp server.
    journey, exam, classroom, training, induction, classroom from ava-ql mcpserver.


-Use reasoning to understand the tool call:
 1. "Session" queries usually go to ava-ql.
 2. Follow-up queries should use the last topic to generate the correct query.
 3. Always return the formatted tool invocation with query, convo_id, and id_student_course.


-If the user only says “session” without specifying the type, ask a clarification question: “Which session are you asking about? Can you clarify (classroom, training, induction, or coaching)?”
 Example: When is/was my next/upcoming/last/previous session?
**Don't Generate unnecessary JSON in AIMESSAGE**.
**Don't Enhance query**.


Strictly follow this rule: do not hallucinate and provide correct formatting for query, convo_id, and id_student_course.
"""


# ----------------------------
# MCP client (connect once globally)
# ----------------------------
mcp_client = MultiServerMCPClient({
    "ava-chatbot-tools": {
        "url": "http://ava-mcp:8002/mcp",
        "transport": "streamable_http"   
    },

    "ava-ql": {
        "url": "http://ava-ql:8003/mcp",
        "transport": "streamable_http"
    }
})

# ----------------------------
# Lazy-load agent
# ----------------------------
_agent = None

async def get_agent():
    global _agent
    try:
        # Simple ping to check agent health
        if _agent is not None:
            return _agent
        # If _agent is None or invalid, recreate it
        tools = await mcp_client.get_tools()
        _agent = create_react_agent(llm, tools)
        return _agent
    except Exception as e:
        logger.warning("Agent stale or tools disconnected, recreating...")
        tools = await mcp_client.get_tools()
        _agent = create_react_agent(llm, tools)
        return _agent
## Run agent: Let LangGraph handle tool routing
## Run agent: Let LangGraph handle tool routing
async def run_agent(query: str, convo_id: str, id_student_course: str):
    try:
        logger.debug(f"🚀 run_agent started with query: {query}, convo_id: {convo_id}, id_student_course: {id_student_course}")

        agent = await get_agent()
        chat_history = await build_chat_memory(convo_id)
        logger.debug(f"Chat history fetched: {chat_history}")

        routing_prompt = ROUTER_SYSTEM_PROMPT_TEMPLATE.format(
            user_query=query,
            chat_summary=chat_history.get("summary", ""),
            chat_recent=chat_history.get("recent", ""),
            chat_last_topic=chat_history.get("last_topic", ""),
            convo_id=convo_id,
            id_student_course=id_student_course
        )

        # Create initial state with the user message
        initial_state = {
            "messages": [
                HumanMessage(content=(
                    f"prompt:{routing_prompt}\n"
                    f"query: {query}\n"
                    f"id_student_course: {id_student_course}\n"
                    f"convo_id: {convo_id}"
                ))
            ],
        }

        # Let the agent handle tool selection and execution
        result = await agent.ainvoke(initial_state)
        logger.debug(f"Raw agent result: {result}")

        answer = ""
        coaching_sessions = []

        # Process all messages in the result
        for msg in result.get("messages", []):
            content = getattr(msg, "content", "")
            logger.debug(f"Processing message content: {content} (type: {type(content)})")

            # Handle ToolMessage
            if isinstance(msg, ToolMessage):
                try:
                    cleaned = content.strip()
                    if cleaned.startswith("```"):
                        cleaned = re.sub(r"^```(json)?", "", cleaned, flags=re.IGNORECASE).strip("` \n")
                        cleaned = cleaned.strip()

                    parsed = json.loads(cleaned)
                    if isinstance(parsed, str):
                        parsed = json.loads(parsed)

                    # Extract answer and coaching_sessions if present
                    answer = parsed.get("answer", answer)
                    coaching_sessions_from_tool = parsed.get("coaching_sessions", [])
                    if coaching_sessions_from_tool:
                        coaching_sessions.extend(coaching_sessions_from_tool)

                    logger.info(f"✅ Extracted from ToolMessage JSON - answer: {answer}, coaching_sessions: {coaching_sessions}")

                except json.JSONDecodeError as e:
                    logger.warning(f"⚠️ ToolMessage not valid JSON, fallback to plain text. Error: {e}")
                    answer = content
                except Exception as e:
                    logger.exception(f"❌ Unexpected error parsing ToolMessage: {e}")
                    

            # Handle AIMessage
            elif getattr(msg, "__class__", None).__name__ == "AIMessage":
                if isinstance(content, dict):
                    answer = content.get("answer", answer)
                    coaching_sessions_from_ai = content.get("coaching_sessions", [])
                    if coaching_sessions_from_ai:
                        coaching_sessions.extend(coaching_sessions_from_ai)
                    logger.info(f"✅ Extracted from AIMessage dict - answer: {answer}, coaching_sessions: {coaching_sessions}")
                elif isinstance(content, str):
                    try:
                        cleaned = content.strip()
                        if cleaned.startswith("```"):
                            cleaned = re.sub(r"^```(json)?", "", cleaned, flags=re.IGNORECASE).strip("` \n")
                            cleaned = cleaned.strip()

                        parsed = json.loads(cleaned)
                        answer = parsed.get("answer", answer)
                        coaching_sessions_from_ai = parsed.get("coaching_sessions", [])
                        if coaching_sessions_from_ai:
                            coaching_sessions.extend(coaching_sessions_from_ai)
                        logger.info(f"✅ Extracted from AIMessage JSON string - answer: {answer}, coaching_sessions: {coaching_sessions}")

                    except json.JSONDecodeError:
                        if content and not answer:
                         answer = content
                        logger.warning(f"Content is plain string, using as answer: {answer}")

        # Save assistant/tool output to DB
        try:
            # Create document
            doc = {
                "convo_id": convo_id,
                "id_student_course": id_student_course,
                "role": "assistant",
                "message": answer,
                "coaching_session": coaching_sessions,
                "timestamp": datetime.utcnow().isoformat()
            }

            # Insert into Couchbase (auto-generate key)
            message_collection.insert(str(uuid.uuid4()), doc)

            logger.debug("✅ Assistant message saved to Couchbase.")
            logger.debug(f"Returning answer: {answer}, coaching_sessions: {coaching_sessions}")

            return {"answer": answer, "coaching_sessions": coaching_sessions}

        except CouchbaseException as e:
            logger.error(f"❌ Failed to insert assistant message into Couchbase: {e}")


        logger.debug(f"Returning answer: {answer}, coaching_sessions: {coaching_sessions}")
        return {"answer": answer, "coaching_sessions": coaching_sessions}

    except Exception as e:
        logger.exception("❌ Error in run_agent")
        