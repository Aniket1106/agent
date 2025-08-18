import datetime
import json
import logging
import traceback
from fastapi import HTTPException
from app.db.db import message_collection
from langchain_core.tools import tool
from app.tools.mongo_data import mongo_data
from app.tools.sql import (
    generate_sql_prompt,
    generate_sql_query,
    generate_natural_answer,
    execute_mysql_query
)
from app.Utils.llm_chain import llm
from langchain_core.messages import HumanMessage
import os
from dotenv import load_dotenv


load_dotenv()
Google_API_KEY = os.getenv("GOOGLE_API_KEY")
TABLE_NAME = os.getenv("TABLE_NAME")

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

CHAT_HISTORY_WINDOW = 4
#need to implement chat history management for SQL tool
SCHEMA_PATH = os.getenv("TABLE_JSON")
with open(SCHEMA_PATH, "r") as f:
    mysql_schema = json.load(f)

@tool
async def sql_tool(json_params: str) -> str:
    """
    SQL tool for processing user queries and interacting with the database.
    """
    params = json.loads(json_params)

    convo_id = params.get("convo_id")
    id_student_course = params.get("id_student_course")
    user_query = params.get("query_input")

    if not convo_id or not id_student_course or not user_query:
        logger.warning("⚠️ [SQL] Missing required fields.")
        raise HTTPException(status_code=400, detail="Missing required fields.")

    answer = None

    try:
        if not id_student_course or not user_query:
            answer = "Missing required fields: id_student_course or query_input."
        else:
            extracted_data = await mongo_data(id_student_course, user_query)

            if not extracted_data:
                answer = "Sorry, I couldn't find any relevant data for your query."

            elif extracted_data.get("source") == "MONGO_ONLY":
                answer = extracted_data.get("answer", "No answer available.")

            elif extracted_data.get("source") == "SQL_REQUIRED":
                id_key = extracted_data.get("id_key")
                ids = extracted_data.get("ids", [])

                if not ids:
                    answer = f"No IDs found for key {id_key}."
                else:
                    sql_prompt = await generate_sql_prompt(mysql_schema, ids, user_query, id_key, TABLE_NAME)
                    sql_query = await generate_sql_query(sql_prompt)
                    logger.info(f"{sql_query}")
                    if not sql_query:
                        logger.warning("⚠️ [SQL] Generated SQL query is empty.")
                        raise HTTPException(status_code=400, detail="Generated SQL query is empty.")

                    try:
                        columns, results = execute_mysql_query(sql_query)

                        if not results:
                            no_data_prompt = f"""
                            You are a helpful assistant.

                            The user asked:
                            \"\"\"{user_query}\"\"\"

                            The SQL query executed successfully but returned no results 
                            for IDs {ids}.

                            Please respond naturally to inform the user that no matching records 
                            were found, and if the query is about upcoming classrooms or trainings, 
                            mention that there are none scheduled.
                            Avoid repeating the IDs unless necessary.
                            """
                            response = await llm.agenerate([[HumanMessage(content=no_data_prompt)]])
                            answer = response.generations[0][0].text.strip()
                        else:
                            answer = await generate_natural_answer(user_query, columns, results)
                            logger.info(f"Generated natural answer: {answer}")

                    except Exception as e:
                        # ✅ Natural LLM-based error response
                        error_prompt = f"""
                        You are a helpful assistant.

                        The user asked:
                        \"\"\"{user_query}\"\"\"

                        Unfortunately, an error occurred while trying to fetch the data from the database.

                        Please explain this to the user in a polite and natural way, without exposing 
                        technical details. If the question is about upcoming trainings or classes, 
                        suggest that there may be a temporary issue retrieving schedules, and encourage 
                        them to try again later.
                        """
                        response = await llm.agenerate([[HumanMessage(content=error_prompt)]])
                        answer = response.generations[0][0].text.strip()

    except Exception as e:
        logger.error("💥 [SQL] Error occurred")
        logger.error(traceback.format_exc())
        answer = f"SQL tool error: {e}"

    # Save assistant message
    await message_collection.insert_one({
        "convo_id": convo_id,
        "id_student_course": id_student_course,
        "role": "assistant",
        "message": answer,
        "timestamp": datetime.datetime.utcnow()
    })
    if not answer:
        logger.warning("⚠️ [SQL] No answer generated.")
    return answer
    
