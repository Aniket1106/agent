import asyncio
import logging
import warnings
from typing import TypedDict, List
from langgraph.prebuilt import create_react_agent
from langchain_core.messages import BaseMessage, HumanMessage
from app.Utils.llm_chain import llm
from langchain_mcp_adapters.client import MultiServerMCPClient
from app.tools.chat_history import build_chat_memory, trigger_background_memory_update
import json
from app.db.db import message_collection
import datetime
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

  
only when user ask for session but doesn't tell which session response : Which session are you asking about? Can you clarify (classroom, training, induction, or coaching)?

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

# ----------------------------
# Run agent: Let LangGraph handle tool routing
# ----------------------------
async def run_agent(query: str, convo_id: str, id_student_course: str):
    try:
        agent = await get_agent()
        chat_history = await build_chat_memory(convo_id) 
        
        # Create the routing prompt with context
        routing_prompt = ROUTER_SYSTEM_PROMPT_TEMPLATE.format(
            user_query=query,
            chat_summary=chat_history.get("summary", ""),
            chat_recent=chat_history.get("recent", ""),
            chat_last_topic=chat_history.get("last_topic", ""),  
            convo_id=convo_id,
            id_student_course=id_student_course
        )
     

        logger.debug(f"📤 Sending query to agent: {query}")
        logger.debug(f"📤 Context: convo_id={convo_id}, id_student_course={id_student_course}")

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

        # Process the result as needed
        logger.debug(f"📥 Received result from agent: {result}")

        if "messages" in result and result["messages"]:
            final_message = result["messages"][-1]

            if hasattr(final_message, 'content'):
                content = final_message.content
                try:
                    # Handle clarifications
                    parsed = json.loads(content)
                    if "clarifications" in parsed:
                        logger.debug("⚠️ Agent requested clarification options")

                        await message_collection.insert_one({
                            "convo_id": convo_id,
                            "id_student_course": id_student_course,
                            "role": "assistant",
                            "message": json.dumps(parsed),
                            "timestamp": datetime.datetime.utcnow()
                        })
                        return {"clarifications": parsed["clarifications"]}
                except Exception:
                    # Not JSON clarifications → probably tool output or plain text
                    pass

                # 💾 Save assistant/tool output (whatever content is)
                await message_collection.insert_one({
                    "convo_id": convo_id,
                    "id_student_course": id_student_course,
                    "role": "assistant",
                    "message": content,
                    "timestamp": datetime.datetime.utcnow()
                })
                logger.debug(f"🤖 Assistant/tool message saved: {content}")

                return content
    except Exception as e:
        logger.exception("❌ Error in run_agent")
        return f"Error processing query: {str(e)}"
