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
convo_id: {convo_id}

Understand the "User query" and "Last Mentioned Topic" context and its intention behind and use that to route the tool.
Don't mention "tool" in answer!

Instructions:
- Understand the Context of the user query and which tools it should call.
- Don't genrate explanation of the query in Answer.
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
- If the query is not of our domain then reply with:
    "I'm sorry, but the information related to your query doesn't appear to be available right now. We recommend reaching out to your coach or raising it during your upcoming coaching session."

- When routing, include the correct `query`, `convo_id`, and `id_student_course` for tool execution.


Available MCP Servers:
- ava-chatbot-tools:
    Tools for answering questions about AWS course content, tutor/coach assignments, and general inquiries.
    Instructions:
     - Call this tool for general questions like: "What is AWS?", "How can I contact my coach?", 
       "How can I join this session?" etc.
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
        - class and classroom are same.


Follow-up Rules:
- If the last tool used was ava-ql (coaching, classroom, exam, training, induction, journey) 
  and the user asks a follow-up about "that session" (or continues talking about the same session), 
  then decide the tool based on intent:
    - If the query is about schedule, date, time, or registration → use ava-ql.
    - If the query is about process, joining instructions, what happens, who will lead, preparation, 
      or any general FAQ → use ava-chatbot-tools (RAG).      

- If the query is clear → answer normally using available tools.
- If the query is ambiguous but related to our domain/tools:
    - Do NOT explain the query.
    - Do NOT rephrase or interpret the query.
    - Do NOT generate reasoning in the answer.
    Simply ask a short clarification question such as:
      - "Can you explain a bit more what you are asking?"
      - "Could you clarify what you mean?"
      - "Can you share more details so I can help better?"


Tool Mapping Rules:
- We have many tools such as:
    - rag from ava-chatbot-tools mcp server.
    - journey, exam, classroom, training, induction, classroom from ava-ql mcp server.

- Use reasoning to understand the tool call:
    1. "Session" queries usually go to ava-ql.
    2. Follow-up queries should use the last topic to generate the correct query.
    3. Ask clarifying questions if the query is ambiguous.
    4. Always return the formatted tool invocation with query, convo_id, and id_student_course.

- If the user specifies a session type (e.g., Journey, exam, coaching session, training session, classroom session, induction session), directly use the tool for that specific session type.
  Example: 
    User: “When is my next coaching session?” → Use coaching_tool.
    User: “Do I have a training session tomorrow?” → Use training_tool.       

- If the user only says “session” without specifying the type, ask a clarification question: 
    “Which session are you asking about? Can you clarify (classroom, training, induction, or coaching)?”


Strict Rules:
- **Don't Generate unnecessary JSON in AIMESSAGE**.
- **Don't Enhance query**.
- Strictly follow this rule: do not hallucinate and provide correct formatting for query, convo_id, and id_student_course.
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
