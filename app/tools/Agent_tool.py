import asyncio
import logging
import warnings
from typing import TypedDict, List
from langgraph.prebuilt import create_react_agent
from langchain_core.messages import BaseMessage, HumanMessage, ToolMessage
from app.Utils.llm_chain import llm
from langchain_mcp_adapters.client import MultiServerMCPClient
from app.tools.chat_history import build_chat_memory, trigger_background_memory_update
import json
from app.db.db import message_collection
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
Understand the query context and its intention behind and use that to route the tool.

Instructions:
- Understand the Context of the user query and which tools it should call.
- If the query is a follow up query, always use the "Last Mentioned Topic" and "Recent Chat History" to fully understand the user intention.
- If the query is a greeting, small talk, or polite phrase (like "hi", "hello", "hey", "thanks", "ok", "welcome", "good morning", etc.):
    → Do NOT call any tool.
    → Respond directly with a short, warm, natural message as BotSmart Assistance.
      Example responses:
        - "Hi there 👋 How can I help you today?"
        - "You're welcome! 😊"
        - "Hello! Hope you’re doing well."
- Decide dynamically which tool to call:
    - Use "ava-ql" for journey, exam, classroom, training, coaching, or induction related queries.
    - Use "ava-chatbot-tools" for general AWS services related questions, FAQs, or coach/tutor inquiries.
- Always generate a clean HumanMessage and AIMESSAGE. Do not hallucinate.
- If the query is ambiguous, ask clarifying questions before calling a tool.
- When routing, include the correct `query`, `convo_id`, and `id_student_course` for tool execution.

Available MCP Servers:
- ava-chatbot-tools: Tools for answering questions about AWS course content, tutor/coach assignments, and general inquiries.
  Instructions:
   - Call this tool for general questions like: "What is AWS?", "How can I contact my coach?", etc.
   - Data includes AWS content, FAQ help for students, and external AWS references.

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
- - If the query is ambiguous:
    → Do NOT explain.
    → Do NOT repeat or rephrase the user query.
    → Always respond with exactly: "Can you clarify the question?"
        - "Can you explain a bit more what you are asking?"
        - "Could you clarify what you mean?"
        - "Can you share more details so I can help better?"
-We have many tools in which such as:
rag from ava-chatbot-tools mcp server.
journey, exam, classroom, training, induction, classroom from ava-ql mcpserver.
If the query is not clear, ask clarification before calling a tool.
Example: when is my next session.

-Use reasoning to understand the tool call:
 1. "Session" queries usually go to ava-ql.
 2. Follow-up queries should use the last topic to generate the correct query.
 3. Ask clarifying questions if the query is ambiguous.
 4. Always return the formatted tool invocation with query, convo_id, and id_student_course.

  
-only when user ask for session but doesn't tell which session response : Which session are you asking about? Can you clarify (classroom, training, induction, or coaching)?
-if the session are mentioned use that tool.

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
    if _agent is None:
        try:
            # Get tools from MCP client
            tools = await mcp_client.get_tools()

            
            _agent = create_react_agent(llm, tools)
            
        except Exception as e:
            logger.exception("❌ Error creating agent with MCP tools")
            # Fallback: create agent without tools
            _agent = create_react_agent(llm,tools)
            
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
        

        initial_state = {"messages": [HumanMessage(content=routing_prompt)]}
        result = await agent.ainvoke(initial_state)
        logger.debug(f"Raw agent result: {result}")

        answer = ""
        coaching_sessions = []

        # Process all messages in the result
        for msg in result.get("messages", []):
            content = getattr(msg, "content", "")
            logger.debug(f"Processing message content: {content} (type: {type(content)})")

            # --- ToolMessage usually contains JSON with coaching_sessions
           
            if isinstance(msg, ToolMessage):
                try:
                    parsed = json.loads(content)

                    # If parsed is still a string, decode again
                    if isinstance(parsed, str):
                        parsed = json.loads(parsed)

                    answer = parsed.get("answer", answer)
                    coaching_sessions = parsed.get("coaching_sessions", coaching_sessions)
                    logger.info(f"✅ Extracted from ToolMessage - answer: {answer}, coaching_sessions: {coaching_sessions}")
                except Exception as e:
                    logger.warning(f"Failed to parse ToolMessage content: {e}, raw content: {content}")

            # --- AIMessage may contain text answer
            elif getattr(msg, "__class__", None).__name__ == "AIMessage":
                if isinstance(content, dict):
                    answer = content.get("answer", answer)
                    coaching_sessions = content.get("coaching_sessions", coaching_sessions)
                    logger.info(f"✅ Extracted from AIMessage dict - answer: {answer}, coaching_sessions: {coaching_sessions}")
                elif isinstance(content, str):
                    try:
                        parsed = json.loads(content)
                        answer = parsed.get("answer", answer)
                        coaching_sessions = parsed.get("coaching_sessions", coaching_sessions)
                        logger.info(f"✅ Extracted from AIMessage JSON string - answer: {answer}, coaching_sessions: {coaching_sessions}")
                    except json.JSONDecodeError:
                        # Plain text
                        answer = content
                        logger.warning(f"Content is plain string, using as answer: {answer}")

        # Save assistant/tool output to DB
        await message_collection.insert_one({
            "convo_id": convo_id,
            "id_student_course": id_student_course,
            "role": "assistant",
            "message": json.dumps({"answer": answer, "coaching_sessions": coaching_sessions}),
            "timestamp": datetime.utcnow()
        })
        logger.debug(f"Assistant message saved to DB.")

        logger.debug(f"Returning answer: {answer}, coaching_sessions: {coaching_sessions}")
        return {"answer": answer, "coaching_sessions": coaching_sessions}

    except Exception as e:
        logger.exception("❌ Error in run_agent")
        return {"answer": f"Error processing query: {str(e)}", "coaching_sessions": []}
