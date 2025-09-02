# This file contains functions for interacting with MongoDB and answering user queries.
# Only MongoDB functions are included here.
import os
import json
import re
from dotenv import load_dotenv
from motor.motor_asyncio import AsyncIOMotorClient
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_core.messages import HumanMessage
from fastapi import HTTPException
import logging
from datetime import datetime
import ast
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
collection = db[MONGO_COLLECTION]  # ✅ make sure this is here at the top level

GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY")

llm_mongo = ChatGoogleGenerativeAI(
    model="gemini-2.0-flash",
    temperature=0,
    top_p=0.6,
    google_api_key=GOOGLE_API_KEY,
)



async def mongo_data(id_student_course: str, user_query: str, convo_id: str) -> dict:
    id_student_course = id_student_course.strip()
    logger.info(f"[MONGO] Processing student ID: {id_student_course}")
    logger.debug(f"[MONGO] Received user query: {user_query}")
    chat_memory = await build_chat_memory(convo_id)


    
    # Load Mongo schema for LLM context
    try:
        with open("Mongo.json", "r") as f:
            mongo_schema = json.load(f)
        schema_str = json.dumps(mongo_schema, indent=2)
        logger.info(f"[MONGO] Mongo schema loaded successfully")
    except Exception as e:
        logger.error(f"[MONGO] Failed to load Mongo.json: {e}")
        
    # Dynamic prompt for LLM
    

    try:
        # Step 1: Get raw LLM output
        prompt = mongo_prompt(id_student_course, user_query, chat_memory, schema_str)
        response = await llm_mongo.agenerate([[HumanMessage(content=prompt)]])
        answer = response.generations[0][0].text.strip()
        if not answer:
            try:
                logger.error(f"[MONGO] Empty response from LLM: {e}")
            except Exception as e:
                logger.error(f"[MONGO] Error occurred while logging empty response: {e}")

    except Exception as e:
        logger.error(f"[MONGO] LLM call failed: {e}")
        

    # Step 2: Clean code fences if any
    if answer.startswith("```"):
        answer = re.sub(r"^```(json|python)?", "", answer).strip()
        answer = re.sub(r"```$", "", answer).strip()

    # Step 3: Parse JSON safely
    try:
        json_output = json.loads(answer)
       
        logger.error("[MONGO] JSON parsed successfully using json.loads")
    except Exception as e1:
        try:
            json_output = ast.literal_eval(answer)
            logger.error("[MONGO] JSON parsed successfully using ast.literal_eval")
        except Exception as e2:
            logger.error(f"[MONGO] JSON parsing failed. json error: {e1}, ast error: {e2}")
            

    # ✅ Step 4: Remove any prefilled "answer" from LLM (we only add it after success)
    if "answer" in json_output:
        del json_output["answer"]

    # Step 5: Validate JSON structure
    if not isinstance(json_output, dict) or "source" not in json_output:
        logger.error(f"[MONGO] Invalid JSON structure")
        

    # Step 6: Extract query details
    source = json_output.get("source", "")
    query_type = json_output.get("query_type", "")
    logger.info(f"[MONGO] source: {source}, query_type: {query_type}")
    query = json_output.get("query", [])
    logger.info(f"[MONGO] query: {query}")

    # -----------------------------
    # 1. Handle MONGO_QUERY
    # -----------------------------
    if source == "MONGO_QUERY":
        try:
            if query_type == "aggregate":
                results = await db.student_programme_journey.aggregate(query).to_list(length=100)
            elif query_type == "find":
                results = await db.student_programme_journey.find(query).to_list(length=100)
            logger.error(f"[MONGO] Query executed successfully, {len(results)} results found.")

        except Exception as e:
            logger.error(f"[MONGO] Query execution failed: {e}")
           

        # Step 7: Generate natural answer using results
        try:
            if not results or len(results) == 0:
                natural_answer = (
                    "Sorry, there is no information available right now. Please contact the @ecareers.com or support staff."
                )
            else:
                today_date = datetime.now().strftime("%d-%m-%Y")
                answer_prompt = f"""
                You are a helpful assistant.Who provide information about student journeys.Who gives extact answer and does not make assumptions.

                today's date:
                {today_date}

                The user asked:
                \"\"\"{user_query}\"\"\"

                Conversation context:
                \"\"\"
                - Conversation Summary: {chat_memory['summary']}
                \"\"\"

                Please provide a natural language answer
                Don't give extra information just stick with the context

                Type 1 Journey Related Question:- 
                - You are currently, Your Next , Your Previous

                TYPE 4 Exam Details Question:-
                When user asks about exam details:
                If exam status is exam_available
                → Answer:
                "You can select the date for your exam as per your convenience."

                If exam status is one of: on_hold, pending, exam_not_available, exam_not_applicable
                → Answer:
                "Exam is not available for you right now. Please complete the '<related_action_title>' to become eligible for the exam."

                If exam status is one of: exam_voucher_requested, exam_assigned

                Check exam_tentative_date vs today’s date:

                If exam_tentative_date > today → "Your exam is scheduled on <exam_tentative_date>."

                If exam_tentative_date == today → "Your exam is today (<exam_tentative_date>)."

                If exam_tentative_date < today → "Your exam was on <exam_tentative_date>."

                    {results}
                """
                response = await llm_mongo.agenerate([[HumanMessage(content=answer_prompt)]])
                natural_answer = response.generations[0][0].text.strip()
        except Exception as e:
            logger.error(f"[MONGO] LLM failed to generate natural answer: {e}")

        # ✅ Add "answer" only after successful execution
        json_output["answer"] = natural_answer
        json_output["results"] = results
        return json_output


    # -----------------------------
    # 2. Handle SQL_REQUIRED
    # -----------------------------
    elif source == "SQL_REQUIRED":
        query_str = json_output.get("query")
        id_key = json_output.get("id_key", [])
        if not isinstance(id_key, list):
            id_key = [id_key]

        if query_str and query_type in ["aggregate", "find"]:
            query = None
            try:
                if isinstance(query_str, str):
                    # 🚨 Prevent placeholder issues
                    if query_str.strip().startswith("<") or query_str.strip() == "":
                        logger.error(f"[MONGO] Invalid placeholder query received: {query_str}")

                    # Try parsing safely
                    try:
                        query = json.loads(query_str)
                    except json.JSONDecodeError:
                        try:
                            query = ast.literal_eval(query_str)
                        except Exception as e:
                            logger.error(f"[MONGO] Query parsing failed: {e}")
                else:
                    query = query_str

                # Ensure aggregate query is always a list
                if query_type == "aggregate":
                    if isinstance(query, dict):
                        query = [query]
                    cursor = collection.aggregate(query)
                else:
                    cursor = collection.find(query)

                results = await cursor.to_list(length=250)
            except Exception as e:
                logger.error(f"[MONGO] Query execution failed: {e}")

            # ✅ Collect IDs as list of dicts keyed by id_key
            ids = []
            for doc in results:
                ids.append({k: doc.get(k) for k in id_key})

            json_output["ids"] = ids
            logger.info(f"[MONGO] IDs based on keys {ids}")
            json_output["id_key"] = id_key
            json_output["results"] = results

        return json_output