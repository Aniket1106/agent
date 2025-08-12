import logging
import datetime
import MySQLdb
from fastapi import HTTPException
from app.db.db import message_collection
from app.Utils.llm_chain import llm
from langchain_core.tools import tool
from dotenv import load_dotenv  
import os

load_dotenv()

MYSQL_HOST= os.getenv("MYSQL_HOST")
MYSQL_PORT= os.getenv("MYSQL_PORT")
MYSQL_CONNECTION= os.getenv("MYSQL_CONNECTION")
MYSQL_USERNAME= os.getenv("MYSQL_USERNAME")
MYSQL_PASSWORD= os.getenv("MYSQL_PASSWORD")
MYSQL_DATABASE= os.getenv("MYSQL_DATABASE")
TABLE_NAME= os.getenv("TABLE_NAME")


logger = logging.getLogger(__name__)

@tool
async def nlp_sql(convo_id: str, id_student_course: str, query_input: str) -> str:
    

    """NLP-SQL agent to handle SQL queries based on natural language input."""

    logger.info("📥 NLP-SQL agent called")
    logger.info(f"convo_id: {convo_id}, id_student_course: {id_student_course}, query_input: {query_input}")

    try:
        # Step 1: Convert NL question to SQL
        sql_prompt = f"""
You are a SQL expert. Convert the following natural language question into a syntactically correct MySQL query.

Question:
\"\"\"{query_input}\"\"\"

Only return the SQL code, no explanation.
"""
        sql_response = await llm.ainvoke(sql_prompt)
        sql_query = sql_response.content.strip().strip(';') if hasattr(sql_response, "content") else str(sql_response)
        logger.info(f"🧾 Generated SQL: {sql_query}")

        # Step 2: Execute SQL query
        conn = MySQLdb.connect(
            host=MYSQL_HOST,
            user=MYSQL_USERNAME,
            passwd=MYSQL_PASSWORD,
            db=MYSQL_DATABASE
        )
        cursor = conn.cursor()
        cursor.execute(sql_query)
        results = cursor.fetchall()
        columns = [desc[0] for desc in cursor.description]
        cursor.close()
        conn.close()
        logger.info(f"📊 SQL executed: {len(results)} rows")

        # Step 3: Create a human-readable summary
        preview = {
            "columns": columns,
            "rows": results[:5]
        }

        llm_input = f"""
You are an assistant. Interpret and summarize the following SQL result based on the user's question.

Question:
\"\"\"{query_input}\"\"\"

SQL Output Preview:
{preview}
"""
        final_response = await llm.ainvoke(llm_input)
        answer = final_response.content if hasattr(final_response, "content") else str(final_response)
        logger.info("✅ NLP-SQL final answer generated")

        # Step 4: Save answer to message history
        await message_collection.insert_one({
            "convo_id": convo_id,
            "id_student_course": id_student_course,
            "role": "assistant",
            "message": answer,
            "timestamp": datetime.datetime.utcnow()
        })

        return answer

    except MySQLdb.Error as db_err:
        logger.exception("❌ MySQL execution failed")
        raise HTTPException(status_code=500, detail=f"MySQL Error: {db_err}")
    except Exception as e:
        logger.exception("❌ NLP-SQL agent failed")
        raise HTTPException(status_code=500, detail=f"NLP-SQL error: {e}")
