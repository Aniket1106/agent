from langchain_core.tools import tool
import logging
from fastapi import HTTPException
from app.tools.nlp_sql import nlp_sql
from app.tools.rag import rag
from app.Utils.llm_chain import llm

logger = logging.getLogger(__name__)

@tool
async def router_agent(convo_id: str, id_student_course: str, query_input: str) -> dict:
    """Router agent to decide between SQL and RAG based on user query."""
    logger.info("🚦 router_agent invoked")
    logger.info(f"convo_id: {convo_id}")
    logger.info(f"id_student_course: {id_student_course}")
    logger.info(f"query_input: {query_input}")

    router_prompt = f"""
You are a smart routing assistant for an educational chatbot.

Analyze the user’s question carefully and decide whether the answer should come from:

SQL: When the user requests specific, factual student data such as their current course progress status, attendance records, schedules, upcoming or next classes, or course start and end dates.
(Examples: “What is my attendance percentage?”, “Show my next class schedule”, “How much of the course have I completed?”)

RAG: When the user asks for general course information, conceptual topics, explanations, FAQs, help or guidance on how to perform tasks, or any non-personalized content.
(Examples: “How can I check my programme progress?”, “What topics are covered in AWS course?”, “How do I reset my password?”, “Tell me about Python basics”)

If the question is about how to do something or seeks help/guidance, always choose RAG even if it relates to progress or courses.

Only respond with exactly one word: "SQL" or "RAG".

Question:
\"\"\"{query_input}\"\"\"
"""

    try:
        logger.info("🧠 Calling LLM to determine agent...")
        decision = await llm.ainvoke(router_prompt)  # async safe

        if hasattr(decision, "content"):
            decision = decision.content
        agent_choice = decision.strip().upper()
        logger.info(f"🤖 Raw LLM decision: {repr(agent_choice)}")
    except Exception as e:
        logger.exception("❌ Routing LLM failed")
        raise HTTPException(status_code=500, detail=f"Routing LLM failed: {e}")

    if agent_choice == "SQL":
        logger.info("➡️ Routing to NLP-SQL agent")
        params = {"convo_id": convo_id, "id_student_course": id_student_course, "query_input": query_input}
        answer = await nlp_sql.ainvoke(params)
        return {"agent": "SQL", "answer": answer}
    elif agent_choice == "RAG":
        logger.info("➡️ Routing to RAG agent")
        params = {"convo_id": convo_id, "id_student_course": id_student_course, "query_input": query_input}
        answer = await rag.ainvoke(params)
        return {"agent": "RAG", "answer": answer}
