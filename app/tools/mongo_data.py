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
        prompt = mongo_prompt(id_student_course, user_query, chat_memory, schema_str)
        response = await llm_mongo.agenerate([[HumanMessage(content=prompt)]])
        answer = response.generations[0][0].text.strip()
    except Exception as e:
        logger.error(f"[MONGO] LLM call failed: {e}")
        raise HTTPException(status_code=500, detail="Failed to generate query from LLM")

    # Clean code fences
    if answer.startswith("```"):
        answer = re.sub(r"^```(json|python)?", "", answer).strip()
        answer = re.sub(r"```$", "", answer).strip()

    # Parse JSON safely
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

    if "answer" in json_output:
        del json_output["answer"]

    # Validate JSON structure
    if not isinstance(json_output, dict) or "source" not in json_output:
        logger.error("[MONGO] Invalid JSON structure")
        raise HTTPException(status_code=500, detail="Invalid LLM response format")

    source = json_output.get("source", "")
    query_type = json_output.get("query_type", "")
    query_str = json_output.get("query", [])

    # 🔧 Normalize query_str globally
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

    if isinstance(query_str, dict):  # Wrap dict in list for aggregate
        query_str = [query_str]

    if not isinstance(query_str, (list, dict)):
        logger.error(f"[MONGO] Invalid query format: {type(query_str)}")
        raise HTTPException(status_code=500, detail="Query must be a list or dict")

    logger.info(f"[MONGO] source: {source}, query_type: {query_type}")
    logger.info(f"[MONGO] query: {query_str}")

    # -----------------------------
    # 1. Handle MONGO_QUERY
    # -----------------------------
    if source == "MONGO_QUERY":
        try:
            if query_type == "aggregate":
                results = await db.student_programme_journey.aggregate(query_str).to_list(length=100)
            elif query_type == "find":
                results = await db.student_programme_journey.find(query_str).to_list(length=100)
            else:
                results = []
            logger.info(f"[MONGO] Query executed successfully, {len(results)} results found.")
        except Exception as e:
            logger.error(f"[MONGO] Query execution failed: {e}")
            results = []

        # Generate natural answer
        try:
            if not results:
                clarification_prompt = f"""
                You are a helpful assistant for student journeys.

                The user asked:
                \"\"\"{user_query}\"\"\"

                Conversation context:
                \"\"\" 
                - Conversation Summary: {chat_memory['summary']}
                \"\"\"

                The query is unclear, ambiguous, or missing details.  
                Instead of giving an empty answer, politely **ask a clarifying question** 
                to gather the missing details from the user before proceeding.
                """
                response = await llm_mongo.agenerate([[HumanMessage(content=clarification_prompt)]])
                natural_answer = response.generations[0][0].text.strip()
            else:
                today_date = datetime.now().strftime("%d-%m-%Y")
                answer_prompt = f"""
                You are a helpful assistant. You provide information about student journeys
                and give exact answers without making assumptions.

                Today's date: {today_date}

                The user asked:
                \"\"\"{user_query}\"\"\"

                Conversation context:
                \"\"\" 
                - Conversation Summary: {chat_memory['summary']}
                \"\"\"

                Results:
                {results}
                """
                response = await llm_mongo.agenerate([[HumanMessage(content=answer_prompt)]])
                natural_answer = response.generations[0][0].text.strip()
        except Exception as e:
            logger.error(f"[MONGO] LLM failed to generate natural answer: {e}")
            natural_answer = "Sorry, I could not generate an answer."

        json_output["answer"] = natural_answer
        json_output["results"] = results
        return json_output

    # -----------------------------
    # 2. Handle SQL_REQUIRED
    # -----------------------------
    elif source == "SQL_REQUIRED":
        id_key = json_output.get("id_key", [])
        if not isinstance(id_key, list):
            id_key = [id_key]

        results = []
        ids = []

        try:
            if query_str and query_type == "aggregate":
                cursor = collection.aggregate(query_str)
                results = await cursor.to_list(length=250)
            elif query_str and query_type == "find":
                cursor = collection.find(query_str)
                results = await cursor.to_list(length=250)
        except Exception as e:
            logger.error(f"[MONGO] Query execution failed: {e}")

        for doc in results:
            ids.append({k: doc.get(k) for k in id_key})

        json_output["ids"] = ids
        json_output["id_key"] = id_key
        json_output["results"] = results
        logger.info(f"[MONGO] IDs based on keys {ids}")

        return json_output