# This file contains functions for interacting with MongoDB and answering user queries.
# Only MongoDB functions are included here.

import os
import json
import re
import ast
import logging
from datetime import datetime
from dotenv import load_dotenv
from motor.motor_asyncio import AsyncIOMotorClient
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_core.messages import HumanMessage
from fastapi import HTTPException

from app.Utils.prompt import mongo_prompt
from app.db.db import message_collection
from app.tools.chat_history import build_chat_memory

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

load_dotenv()

# MongoDB config
MONGO_URI = os.getenv("MONGO_URI")
MONGO_DB = os.getenv("MONGO_DB")
MONGO_COLLECTION = os.getenv("MONGO_COLLECTION")

client = AsyncIOMotorClient(MONGO_URI)
db = client[MONGO_DB]
collection = db[MONGO_COLLECTION]  # ✅ available globally

GOOGLE_API_KEY1 = os.getenv("GOOGLE_API_KEY1")

llm_mongo = ChatGoogleGenerativeAI(
    model="gemini-2.0-flash",
    temperature=0,
    top_p=0.6,
    google_api_key=GOOGLE_API_KEY1,
)

# Load Mongo schema
try:
    with open("Mongo.json", "r") as f:
        mongo_schema = json.load(f)
    schema_str = json.dumps(mongo_schema)
    logger.info(f"[MONGO] Mongo schema loaded successfully")
except Exception as e:
    logger.error(f"[MONGO] Failed to load Mongo.json: {e}")
    schema_str = ""


# -----------------------------
# Main Function
# -----------------------------
async def mongo_data(id_student_course: str, user_query: str, convo_id: str) -> dict:
    id_student_course = id_student_course.strip()
    logger.info(f"[MONGO] Processing student ID: {id_student_course}")
    logger.debug(f"[MONGO] Received user query: {user_query}")
    chat_memory = await build_chat_memory(convo_id)

    # Step 1: Get raw LLM output
    try:
        prompt_text = mongo_prompt(id_student_course, user_query, chat_memory, schema_str)
        response = await llm_mongo.agenerate([[HumanMessage(content=prompt_text)]])
        answer = response.generations[0][0].text.strip()
    except Exception as e:
        logger.error(f"[MONGO] LLM call failed: {e}")
        raise HTTPException(status_code=500, detail="Failed to generate query from LLM")

    # Remove code fences
    if answer.startswith("```"):
        answer = re.sub(r"^```(json|python)?", "", answer).strip()
        answer = re.sub(r"```$", "", answer).strip()

    # Parse LLM JSON safely
    try:
        json_output = json.loads(answer)
        logger.info("[MONGO] JSON parsed successfully using json.loads")
    except Exception as e1:
        try:
            json_output = ast.literal_eval(answer)
            logger.info("[MONGO] JSON parsed successfully using ast.literal_eval")
        except Exception as e2:
            logger.error(f"[MONGO] JSON parsing failed. json error: {e1}, ast error: {e2}")
            raise HTTPException(status_code=500, detail="Invalid JSON returned from LLM")

    # Remove any pre-generated answer from LLM
    json_output.pop("answer", None)

    # -----------------------------
    # Validate JSON structure
    # -----------------------------
    if not isinstance(json_output, dict) or "source" not in json_output:
        logger.error("[MONGO] Invalid JSON structure")
        raise HTTPException(status_code=500, detail="Invalid LLM response format")

    # Only require 'query' for SQL_REQUIRED
    if json_output["source"] == "SQL_REQUIRED" and "query" not in json_output:
        logger.error("[MONGO] SQL_REQUIRED response missing 'query'")
        raise HTTPException(status_code=500, detail="Invalid LLM response format")

    source = json_output.get("source")
    query_type = json_output.get("query_type")
    query_str = json_output.get("query")

    # Ensure query is always list/dict, not string
    if isinstance(query_str, str):
        try:
            query_str = json.loads(query_str)
            logger.info("[MONGO] Query parsed from string using json.loads")
        except Exception:
            try:
                query_str = ast.literal_eval(query_str)
                logger.info("[MONGO] Query parsed from string using ast.literal_eval")
            except Exception as e:
                logger.error(f"[MONGO] Could not parse query string: {e}")
                raise HTTPException(status_code=500, detail="Query is not valid JSON or list")

    # Aggregate queries must always be a list
    if isinstance(query_str, dict) and query_type == "aggregate":
        query_str = [query_str]

    if not isinstance(query_str, (list, dict)) and source == "SQL_REQUIRED":
        logger.error(f"[MONGO] Invalid query format: {type(query_str)}")
        raise HTTPException(status_code=500, detail="Query must be a list or dict")

    logger.info(f"[MONGO] source: {source}, query_type: {query_type}")
    logger.info(f"[MONGO] query: {query_str}")

    # -----------------------------
    # Handle MONGO_QUERY or CLARIFICATION_REQUIRED
    # -----------------------------
    if source in ["MONGO_QUERY", "CLARIFICATION_REQUIRED"]:
        results = []

        if source == "MONGO_QUERY":
            try:
                if query_type == "aggregate":
                    results = await db.student_programme_journey.aggregate(query_str).to_list(length=100)
                elif query_type == "find":
                    results = await db.student_programme_journey.find(query_str).to_list(length=100)
                logger.info(f"[MONGO] Query executed successfully, {len(results)} results found.")
            except Exception as e:
                logger.error(f"[MONGO] Query execution failed: {e}")
                results = []

            # Generate natural answer
            natural_answer = ""
        try:
            today_date = datetime.now().strftime("%d-%m-%Y")
            answer_prompt = f"""
            Provide precise answers based on the query results.
            Use **Bold** letters for important points.
            Don't mention "Based on your query" and other similar phrases in Answers.
            Give Answer in concise manner and user friedly way with proper formating.
            Always Understand the question does it require chat_history for context or not.
            Don't Assume ever question might be a fallback or follow-up questions.
            Don't Mention Id's and Internal Field Names in the Answer.
            For Exam: If the status is "Pending" answer should be As your your current journey status you have not completed "title" please complete it to proceed further.Similaraly for other status as well.

            If no results are found, respond with "No relevant information found please contact support team or [cs@e-careers.com]."

            User Query: {user_query}
            Date: {today_date}
            Conversation Summary: {chat_memory['summary']}
            Last 10 Messages: {chat_memory['recent']}
            Last Mentioned Topic: {chat_memory['last_topic']}
            
            Results: {results if results else 'No results found.'}
            """
            response = await llm_mongo.agenerate([[HumanMessage(content=answer_prompt)]])
            natural_answer = response.generations[0][0].text.strip()
        except Exception as e:
            logger.error(f"[MONGO] LLM failed to generate natural answer: {e}")

        if source == "CLARIFICATION_REQUIRED":
            # fallback to LLM’s clarification message if provided
            natural_answer = (
                json_output.get("message") 
                or natural_answer 
                or "I could not clearly determine what you want. Please clarify your request."
            )

        json_output["results"] = results
        json_output["answer"] = natural_answer

    # -----------------------------
    # Handle SQL_REQUIRED
    # -----------------------------
    elif source == "SQL_REQUIRED":
        id_key = json_output.get("id_key", [])
        if not isinstance(id_key, list):
            id_key = [id_key]

        results = []
        ids = []

        try:
            if query_type == "aggregate":
                cursor = collection.aggregate(query_str)
                results = await cursor.to_list(length=250)
            elif query_type == "find":
                cursor = collection.find(query_str)
                results = await cursor.to_list(length=250)
        except Exception as e:
            logger.error(f"[MONGO] Query execution failed: {e}")

        for doc in results:
            ids.append({k: doc.get(k) for k in id_key})

        json_output["results"] = results
        json_output["ids"] = ids
        json_output["id_key"] = id_key
        logger.info(f"[MONGO] IDs extracted: {ids}")

    return json_output
