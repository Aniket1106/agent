import asyncio
import json
from typing import TypedDict, List
from langgraph.graph import StateGraph, START
from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage, AIMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from app.tools.rag_tool import rag
from app.tools.nlp_sql_tool import sql_tool
import logging



logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# --- Custom state type ---
class CustomState(TypedDict):
    messages: List[BaseMessage]
    convo_id: str
    id_student_course: str

if not CustomState.__required_keys__:
    logger.warning("⚠️ [AGENT] CustomState is missing required keys")

# --- Tools ---
tools = [rag, sql_tool]
if not tools:
    logger.warning("⚠️ [AGENT] No tools available for routing.")

# --- Router system prompt ---
ROUTER_SYSTEM_PROMPT = """
You are a smart routing assistant for an educational chatbot.

Analyze the user’s question carefully and decide whether the answer should come from:

- sql_tool: When the user requests specific, factual student data such as their current course progress status, attendance records, schedules, upcoming or next classes, or course start and end dates.
(Examples: “What is my attendance percentage?”, “Show my next class schedule”, “How much of the course have I completed?”)

- rag: When the user asks for general course information, conceptual topics, explanations, FAQs, help or guidance on how to perform tasks, or any non-personalized content.
(Examples: “How can I check my programme progress?”, “What topics are covered in AWS course?”, “How do I reset my password?”, “Tell me about Python basics”)

If the question is about how to do something or seeks help/guidance, always choose RAG even if it relates to progress or courses.
If the question is a follow-up question, consider the context and whether to use rag or sql_tool.
Respond ONLY in JSON with format:
{
  "tool_name": "<rag|sql_tool>",
  "tool_input": "<the user query here>"
}
"""

# ---------------------------
# CALL MODEL & EXECUTE TOOL
# ---------------------------
async def call_model(state: CustomState):
    try:
        messages = state.get("messages", [])
        system_message = SystemMessage(content=ROUTER_SYSTEM_PROMPT)
        if not messages or not isinstance(messages[0], SystemMessage):
            messages = [system_message] + messages

        if not any(isinstance(m, HumanMessage) and m.content.strip() for m in messages):
            return {"messages": [], "tool_result": None, "routing_decision": None}

        # Initialize model WITHOUT tool binding (we choose manually)
        model = ChatGoogleGenerativeAI(
            model="gemini-2.0-flash-exp",
            temperature=0.7,
            convert_system_message_to_human=True,
            max_tokens=3072
        )

        # Call model
        response = await model.ainvoke(messages)
        if not response:
            logger.warning("⚠️ [AGENT] Model response is empty.")
            return {"messages": [], "tool_result": None, "routing_decision": None}

        # --- Clean JSON string ---
        content_str = response.content.strip()
        if content_str.startswith("```json"):
            content_str = content_str[len("```json"):].strip()
        elif content_str.startswith("```"):
            content_str = content_str[3:].strip()
        if content_str.endswith("```"):
            content_str = content_str[:-3].strip()

        # --- Parse JSON ---
        try:
            data = json.loads(content_str)
            tool_name = data.get("tool_name")
            tool_input = data.get("tool_input")
        except Exception as e:
            logger.warning(f"⚠️ Failed to parse model JSON: {e}")
            return {
                "messages": [AIMessage(content=f"Error parsing tool_call JSON: {e}")],
                "tool_result": None,
                "routing_decision": None
            }

        # --- Always wrap tool payload the same way ---
        tool_input_payload = json.dumps({
            "convo_id": state.get("convo_id"),
            "id_student_course": state.get("id_student_course"),
            "query_input": tool_input
        })

        # --- Find and call tool ---
        tool_func = next((t for t in tools if t.name == tool_name), None)
        if not tool_func:
            return {
                "messages": [AIMessage(content=f"Tool '{tool_name}' not found")],
                "tool_result": None,
                "routing_decision": tool_name
            }
        if not tool_input:
            logger.warning("⚠️ [AGENT] Empty tool_input for tool call")

        try:
            if hasattr(tool_func, "ainvoke") and asyncio.iscoroutinefunction(tool_func.ainvoke):
                tool_output = await tool_func.ainvoke(tool_input_payload)
            else:
                tool_output = await asyncio.to_thread(tool_func, tool_input_payload)
        except Exception as e:
            return {
                "messages": [AIMessage(content=f"Error executing tool '{tool_name}': {e}")],
                "tool_result": None,
                "routing_decision": tool_name
            }
        if not tool_output:
            logger.warning(f"⚠️ [AGENT] Tool '{tool_name}' returned no output.")
            return {
                "messages": [AIMessage(content=f"Tool '{tool_name}' returned no output.")],
                "tool_result": None,
                "routing_decision": tool_name
            }

        return {
            "messages": [AIMessage(content=str(tool_output))],
            "tool_result": str(tool_output),
            "routing_decision": tool_name
        }

    except Exception as e:
        import traceback
        logger.error(traceback.format_exc())
        return {
            "messages": [AIMessage(content=f"Error in call_model: {e}")],
            "tool_result": None,
            "routing_decision": None
        }

# --- Build simplified workflow ---
workflow = StateGraph(CustomState)
workflow.add_node("agent", call_model, is_async=True)
workflow.add_edge(START, "agent")
app = workflow.compile()

if not app:
    logger.warning("⚠️ [AGENT] Workflow compilation failed.")   
