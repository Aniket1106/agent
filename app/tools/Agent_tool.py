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
- If user is asking follow up questions, enhance the query with context from the conversation based on Last Mentioned Topic and Recent Chat History.And pass that question to tool.
- Undertsand the question and Use the Available tools.
Available MCP Servers:
- ava-chatbot-tools: Tools for answering questions about AWS course content, tutor/coach assignments, and general inquiries.
  Instructions:
    - When ever there is a query related to Course Content, Assignment or General Question where User Query start "how" or "why" or "Explain" or "What" and contains "Course Content" or  or "General Question" use ava-chatbot-tools tool.Because Course Content, Assignment and General Question related question.
    - This will Contain Course Content, FAQ and generic question related to course.
    - Understand the query if there query sounds like askoing for help it would be related to FAQ related of Coach,Exam,Induction,Porgramme Journey etc.

- ava-ql:
  description: >
    Tool for querying the journey, exam, classroom, training, coaching, and induction database 
    for specific information.
  instructions: |
    Use this tool for queries about:
      - class/classroom session,journey,exam,training session,induction session,coaching session.
      - This means the tool should dynamically handle any natural language query 
        that asks "Where / When / What" about a student's Journey, Exam, Classroom, 
      - Training, Coaching, or Induction, without relying on fixed example phrases.

    Example: What is the status of my journey?
             Classroom session?
             Is there any exam schudle for me?  

-We have many tools in which such as:
rag from ava-chatbot-tools mcp server.
journey,exam,classroom,training,induction,classroom from ava-ql mcpserver.
When if the query is not clear asking clarification question.
Example: when is my next session.

-Use reasoning to understand the tool call
 1. Season means ava-ql
 2. ava-ql have journey,exam,classroom,training,induction,classroom this tools
 3. Session can be of any tool
 4. Ask clarifications the question
response : Which sesson you are asking for can you clarify(journey,exam,classroom,training,induction,classroom) 



**Don't Mix the query and the json_params format of the tool**
**Don't Generate unnessary json in the using this prompt in AIMESSAGE**.


Strictly follow this rule don't hallucinate and given extra formating to the query,convo_idand id_student_course

"""

# ----------------------------
# MCP client (connect once globally)
# ----------------------------
mcp_client = MultiServerMCPClient({
    "ava-chatbot-tools": {
        "url": "http://10.35.10.75:8002/mcp",
        "transport": "streamable_http"   
    },

    "ava-ql": {
        "url": "http://10.35.10.75:8003/mcp",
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
