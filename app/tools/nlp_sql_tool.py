import datetime
import json
import logging
import traceback
from fastapi import HTTPException
import json
from app.db.db import message_collection
from langchain_core.tools import tool
from app.tools.mongo_data import mongo_data
from app.tools.sql import (
    generate_sql_prompt,
    generate_sql_query,
    generate_natural_answer,
    execute_mysql_query
)
from app.tools.chat_history import build_chat_memory,trigger_background_memory_update
from app.Utils.llm_chain import llm
from langchain_core.messages import HumanMessage
  # ✅ Import your chat memory
import os
from dotenv import load_dotenv

load_dotenv()
Google_API_KEY = os.getenv("GOOGLE_API_KEY")
TABLE_NAME = os.getenv("TABLE_NAME")

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)



# Load MySQL schema
SCHEMA_PATH = os.getenv("TABLE_JSON")
with open(SCHEMA_PATH, "r") as f:
    mysql_schema = json.load(f)

@tool
async def sql_tool(json_params: str) -> str:
    """
    SQL tool for processing user queries and interacting with the database,
    now integrated with chat memory.
    """
    params = json.loads(json_params)

    convo_id = params.get("convo_id")
    id_student_course = params.get("id_student_course")
    user_query = params.get("query_input")

    if not convo_id or not id_student_course or not user_query:
        logger.error(" [SQL] Missing required fields.")
        

    answer = None

    try:
        # -----------------------------
        # 1. Build chat memory
        # -----------------------------
        chat_memory = await build_chat_memory(convo_id)

        # -----------------------------
        # 2. Fetch extracted data from Mongo
        # -----------------------------
        extracted_data = await mongo_data(id_student_course, user_query, convo_id)

        if not extracted_data:
            logger.error("[SQL] No extracted data found.")

        elif extracted_data.get("source") in ("MONGO_QUERY", "MONGO_ONLY"):
            # Handle direct Mongo results
            answer = extracted_data.get("answer", "No answer available.")

        elif extracted_data.get("source") == "SQL_REQUIRED":
            id_key = extracted_data.get("id_key")
            ids = extracted_data.get("ids", [])

            if not ids:
       

                answer_prompt = f"""
                If no results are found, respond exactly with:
                "Please contact the support team at <a href='mailto:cs@e-careers.com'>cs@e-careers.com</a>."
                

                Provide precise answers based on the query results.
                Use **Bold** letters for important points.

                User Query: {user_query}
                Last Mentioned Topic: {chat_memory['last_topic']}
                """

                response = await llm.agenerate([[HumanMessage(content=answer_prompt)]])
                answer = response.generations[0][0].text.strip()
                logger.warning("[SQL] No IDs extracted, skipping SQL execution.")

            else:
                # 1. Generate SQL prompt
                sql_prompt = await generate_sql_prompt(mysql_schema, ids, user_query, id_key, convo_id)
                sql_query = await generate_sql_query(sql_prompt)

                # 2. Execute SQL
                columns, results = execute_mysql_query(sql_query)

                # 3. Generate natural answer
                answer = await generate_natural_answer(user_query, columns, results)

        elif extracted_data.get("source") == "CLARIFICATION_REQUIRED":
            # -----------------------------
            # Dynamic clarification using LLM
            # -----------------------------
            clarification_prompt = f"""
    The user asked: "{user_query}"

    Conversation context:
    - Conversation Summary: {chat_memory['summary']}
    - Recent Chat History: {chat_memory['recent']}
    - Last Mentioned Topic: {chat_memory['last_topic']}

    The query could not be mapped to a specific type (classroom, coaching, training, induction, exam, journey). 
    Ask the user politely to clarify which type they mean. Respond naturally.
    """
            try:
                response = await llm.agenerate([[HumanMessage(content=clarification_prompt)]])
                answer = response.generations[0][0].text.strip()
            except Exception as e:
                logger.error(f"[SQL] LLM failed to generate clarification: {e}")
                # Fallback to static message from mongo_data
                answer = extracted_data.get("message", "No clarification message available.")

            if not extracted_data.get("ids"):
                logger.info("[SQL] No IDs extracted for SQL query, skipping SQL generation.")

            else:
                # -----------------------------
                # 3. Generate SQL using chat memory context
                # -----------------------------
                sql_prompt = await generate_sql_prompt(
                    mysql_schema,
                    extracted_data.get("ids", []),
                    user_query,
                    extracted_data.get("id_key", [])
                )

                # Append chat_memory if needed
                sql_prompt = f"{sql_prompt}\n\n-- Conversation Context:\n{chat_memory}"

                sql_query = await generate_sql_query(sql_prompt)

                if not sql_query:
                    logger.error("[SQL] Generated SQL query is empty.")

                try:
                    columns, results = execute_mysql_query(sql_query)
                    logger.info(f"columns: {columns}")
                    logger.info(f"results: {results}")

                    if not results:
                        no_data_prompt = f"""
    You are a helpful assistant.

    The user asked:
    \"\"\"{user_query}\"\"\"

    The SQL query executed successfully but returned no results 
    for IDs {extracted_data.get("ids", [])}.

    Conversation context:
    \"\"\"
    - Conversation Summary: {chat_memory['summary']}
    - Recent Chat History: {chat_memory['recent']}
    - Last Mentioned Topic: {chat_memory['last_topic']}
    \"\"\"

    Please respond naturally to inform the user that no matching records 
    were found, and if the query is about upcoming classrooms or trainings, 
    mention that there are none scheduled.
    Avoid repeating the IDs unless necessary.
    """
                        response = await llm.agenerate([[HumanMessage(content=no_data_prompt)]])
                        answer = response.generations[0][0].text.strip()

                    else:
                        # -----------------------------
                        # 4. Generate natural answer with chat memory
                        # -----------------------------
                        answer = await generate_natural_answer(user_query, columns, results)

                except Exception as e:
                    # Natural LLM-based error response
                    error_prompt = f"""
    You are a helpful assistant.

    The user asked:
    \"\"\"{user_query}\"\"\"

    Conversation context:
    \"\"\"
    - Conversation Summary: {chat_memory['summary']}
    - Recent Chat History: {chat_memory['recent']}
    - Last Mentioned Topic: {chat_memory['last_topic']}\"\"\"

    Unfortunately, an error occurred while trying to fetch the data from the database.

    Please explain this to the user in a polite and natural way, without exposing 
    technical details. If the question is about upcoming trainings or classes, 
    suggest that there may be a temporary issue retrieving schedules, and encourage 
    them to try again later.
    """
                    response = await llm.agenerate([[HumanMessage(content=error_prompt)]])
                    answer = response.generations[0][0].text.strip()
                    logger.info(f"SQL Answer : {answer}")

    except Exception as e:
        logger.error("[SQL] Error occurred")
        logger.error(traceback.format_exc())
        answer = f"SQL tool error: {e}"
        trigger_background_memory_update(convo_id)

    # Save assistant message
    await message_collection.insert_one({
        "convo_id": convo_id,
        "id_student_course": id_student_course,
        "role": "assistant",
        "message": answer,
        "timestamp": datetime.datetime.utcnow()
    })

    if not answer:
        logger.error("[SQL] No answer generated.")

    return answer
