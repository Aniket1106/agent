import asyncio
import json
import logging
import warnings
import traceback
from typing import TypedDict, List
from langgraph.graph import StateGraph, START
from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage, AIMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from app.tools.rag_tool import rag
from app.tools.nlp_sql_tool import sql_tool
from app.tools.chat_history import build_chat_memory,trigger_background_memory_update

# ---------------------------
# LOGGING SETUP
# ---------------------------
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)
warnings.filterwarnings(
    "ignore",
    category=UserWarning,
    module="langchain_google_genai.chat_models"
)

# ---------------------------
# CUSTOM STATE
# ---------------------------
class CustomState(TypedDict):
    messages: List[BaseMessage]
    convo_id: str
    id_student_course: str

if not CustomState.__required_keys__:
    logger.warning("[AGENT] CustomState is missing required keys")

# ---------------------------
# TOOLS
# ---------------------------
tools = [rag, sql_tool]
if not tools:
    logger.warning("[AGENT] No tools available for routing.")

# ---------------------------
# ROUTER SYSTEM PROMPT TEMPLATE
# ---------------------------
ROUTER_SYSTEM_PROMPT_TEMPLATE = """
You are a smart routing assistant for an educational chatbot.

User query context:
{user_query}

Conversation Summary:
{chat_summary}

Recent Chat History:
{chat_recent}

Last Mentioned Topic:
{chat_last_topic}

Decide whether the user query should go to:
- sql_tool: For factual student data (attendance, course progress, schedules, start/last dates, Journey , Session, Training, Class/Classroom)
- rag: For general guidance, FAQs, conceptual questions, greetings, or any non-personalized content
- rag: If the query is ambiguous or you are unsure for cross questioning.


Special Rule for Greetings/Thanks:
- Always use **rag** to generate polite acknowledgments for greetings or thanks.
- Do NOT route greetings/thanks to any other tool.

Respond ONLY in JSON format:
{{
    "tool_name": "<rag|sql_tool>",
    "tool_input": "<the user query or friendly greeting>"
}}


Additional Instructions:
- If the user provides clarification during cross questioning, re-evaluate and choose the tool based on clarified intent.
- Always Understand the question does it require chat_history for context or not.
- Don't Assume ever question might be a fallback or follow-up questions.
"""


# ---------------------------
# CALL MODEL & EXECUTE TOOL
# ---------------------------
async def call_model(state: CustomState):
    try:
        messages = state.get("messages", [])

        # --- Build chat memory ---
        chat_memory = await build_chat_memory(state["convo_id"])
        if not chat_memory:
            logger.error(f"Chat memory failed for convo_id {state['convo_id']}")

        # --- Inject chat memory into router prompt ---
        router_prompt = ROUTER_SYSTEM_PROMPT_TEMPLATE.format(
            user_query=messages[-1].content,   # last human query
            chat_summary=chat_memory["summary"],
            chat_recent=chat_memory["recent"],
            chat_last_topic=chat_memory["last_topic"]
        )
        trigger_background_memory_update(state["convo_id"])
        if not state.get("convo_id"):
            logger.error(f"Chat memory update failed for convo_id {state['convo_id']}")

        system_message = SystemMessage(content=router_prompt)

        if not messages or not isinstance(messages[0], SystemMessage):
            messages = [system_message] + messages

        if not any(isinstance(m, HumanMessage) and m.content.strip() for m in messages):
            return {"messages": [], "tool_result": None, "routing_decision": None}

        # --- Initialize Gemini model ---
        model = ChatGoogleGenerativeAI(
            model="gemini-2.0-flash-exp",
            temperature=0.7,
            convert_system_message_to_human=True,
            max_tokens=3072,
            max_retries=0
        )

        # --- Call Gemini ---
        response = await model.ainvoke(messages)
        if not response:
            logger.warning("Model response is empty.")
            return {
                "messages": [AIMessage(content="Technical issue, please contact support.")],
                "tool_result": None,
                "routing_decision": None
            }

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
            logger.warning(f"Failed to parse model JSON: {e}")
            return {
                "messages": [AIMessage(content="Technical issue, please contact support.")],
                "tool_result": None,
                "routing_decision": None
            }

        # --- Wrap tool payload ---
        tool_input_payload = json.dumps({
            "convo_id": state.get("convo_id"),
            "id_student_course": state.get("id_student_course"),
            "query_input": tool_input
        })

        # --- Find & call tool ---
        tool_func = next((t for t in tools if t.name == tool_name), None)
        if not tool_func:
            logger.info(f"Tool '{tool_name}' not found, using 'rag' as fallback.")
            tool_func = rag

        if not tool_input:
            logger.warning("Empty tool_input for tool call")

        try:
            if hasattr(tool_func, "ainvoke") and asyncio.iscoroutinefunction(tool_func.ainvoke):
                tool_output = await tool_func.ainvoke(tool_input_payload)
            else:
                tool_output = await asyncio.to_thread(tool_func, tool_input_payload)
        except Exception as e:
            logger.error(f"Error executing tool '{tool_name}': {e}")
            return {
                "messages": [AIMessage(content="Technical issue, please contact support.")],
                "tool_result": None,
                "routing_decision": tool_name
            }

        return {
            "messages": [AIMessage(content=str(tool_output))],
            "tool_result": str(tool_output),
            "routing_decision": tool_name
        }

    except Exception as e:
        logger.error("Exception in call_model")
        logger.error(traceback.format_exc())
        return {
            "messages": [AIMessage(content="Technical issue, please contact support.")],
            "tool_result": None,
            "routing_decision": None
        }

# ---------------------------
# WORKFLOW
# ---------------------------
workflow = StateGraph(CustomState)
workflow.add_node("agent", call_model, is_async=True)
workflow.add_edge(START, "agent")
app = workflow.compile()

if not app:
    logger.warning("Workflow compilation failed.")