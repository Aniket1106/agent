import json
import re
import os
import MySQLdb
from click import prompt
from dotenv import load_dotenv
from langchain_google_genai import ChatGoogleGenerativeAI    
from langchain_core.messages import HumanMessage

import logging
from datetime import datetime



logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

load_dotenv()


GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY")



# MySQL config
MYSQL_HOST = os.getenv("MYSQL_HOST")
MYSQL_PORT = int(os.getenv("MYSQL_PORT"))
MYSQL_USERNAME = os.getenv("MYSQL_USERNAME")
MYSQL_PASSWORD = os.getenv("MYSQL_PASSWORD")
MYSQL_DATABASE = os.getenv("MYSQL_DATABASE")
TABLE_NAME = os.getenv("TABLE_NAME")

llm_sql = ChatGoogleGenerativeAI(
    model="gemini-2.0-flash",
    temperature=0,
    google_api_key=GOOGLE_API_KEY,
)

# Load MySQL schema once
SCHEMA_PATH = os.getenv("TABLE_JSON")
with open(SCHEMA_PATH, "r") as f:
    mysql_schema = json.load(f)




def execute_mysql_query(sql_query: str):
    """Run a SQL query on MySQL and return columns + results."""
    conn = MySQLdb.connect(
        host=MYSQL_HOST,
        port=MYSQL_PORT,
        user=MYSQL_USERNAME,
        passwd=MYSQL_PASSWORD,
        db=MYSQL_DATABASE,
        charset='utf8mb4',
    )
    cursor = conn.cursor()
    cursor.execute(sql_query)
    results = cursor.fetchall()
    columns = [desc[0] for desc in cursor.description]
    cursor.close()
    conn.close()
    return columns, results

async def generate_sql_prompt(schema: dict, extracted_ids: list, user_query: str, id_key_name) -> str:
    """
    Dynamically generate SQL prompt based on schema and user query.
    Always include cohort_code in OR conditions with either id_action or course_code if present.
    """
    schema_str = json.dumps(schema, indent=2)

    # Mapping Mongo keys to SQL columns
    column_map = {
        "id_classroom_training": "training_id",
        "id_programme": "programme_id",
        "id_student_course": "id_student_course",
        "cohort_code": "cohort_code",
        "id_action": "id_action",
        "course_code": "course_code"
    }

    # Map the key(s)
    if isinstance(id_key_name, list):
        mysql_columns = [column_map.get(key, key) for key in id_key_name]
    else:
        mysql_columns = [column_map.get(id_key_name, id_key_name)]

    
    prompt = f"""
You are a highly skilled SQL expert.

You have the following MySQL database schema:
{schema_str}

User query:
\"\"\"{user_query}\"\"\"

Identifiers:
- Mongo keys: {id_key_name}
- Mapped SQL columns: {mysql_columns}
- Extracted ID values: {extracted_ids}

Task:
1. Identify the correct table(s) based on the user query:
   - For keywords like "class", "classroom", "training" → use `view_classroom_training`.
   - For "coaching session" → filter using `cohort_code` always.
       - If action type is "Virtual Classroom" or "eLearning" → filter using `cohort_code OR course_code`.
       - If action type is "Learning Resources" or "Training" → filter using `cohort_code OR id_action`.
       - Always join `view_sms_session_enrolments (id_student_course)` with `view_sms_sessions (id_session)` for schedule details.
   - For "exam" queries → use exam tables if present.
   - Otherwise → select from the table(s) containing the mapped SQL columns.

2. SQL Query Generation Rules:
   - Use the extracted IDs in the WHERE clause.
   - Always include `(cohort_code = <value>` OR `(id_action = <value>` OR `(course_code = <value>` if applicable) in the WHERE clause.
   - Always wrap OR conditions in parentheses.
   - Use proper table joins where necessary.
   - Do NOT include markdown, explanations, or comments.
   - Return only a raw executable SQL query.
"""

    return prompt.strip()


async def generate_sql_query(prompt: str, max_retries: int = 3) -> str:
    """
    Generate a valid SQL query string using the LLM, with retries and cleanup.
    """
    for attempt in range(max_retries):
        response = await llm_sql.agenerate([[HumanMessage(content=prompt)]])
        sql = response.generations[0][0].text.strip()
        logger.info(f"[SQL_GEN] Raw generated SQL (attempt {attempt+1}): {sql}")

        # 🧹 Clean markdown fences or extra formatting
        sql = re.sub(r"^```sql\s*", "", sql, flags=re.IGNORECASE)
        sql = re.sub(r"^```", "", sql)
        sql = re.sub(r"```$", "", sql)
        sql = sql.strip().rstrip(";")

        if "select" in sql.lower() and "from" in sql.lower():
            return sql
        else:
            logger.warning(f"[SQL_GEN] Generated SQL invalid, retrying ({attempt+1}/{max_retries})...")

    raise ValueError("❌ Failed to generate a valid SQL query after retries.")


async def generate_natural_answer(user_query: str, columns: list, rows: list) -> str:
    preview = {
        "columns": columns,
        "rows": rows
    }
    logger.info(f"SQL query result preview: {json.dumps(preview,default=str)}")
       # ✅ Automatically fetch today's date
    today_date = datetime.now().strftime("%d-%m-%Y")
    prompt = f"""
You are an assistant.

Given the user's question:
\"\"\"{user_query}\"\"\"

And this SQL query result preview:
```json
{json.dumps(preview,default=str)}
```

And today's date:
\"\"\"{today_date}\"\"\"
Don't Mention today's date in the response.
Please provide a clear, concise, human-readable answer summarizing the result.
Do not include raw table data, just a natural language response.
Also understand the query and return answer as proper way that you explain it.
using the today date {today_date} compare the results with today's date and provide a summary but dont mention today's date.
Use proper answer formating using Nouns,Adverbs,Adjectives,Past,future,present tense.

"""
    response = await llm_sql.agenerate([[HumanMessage(content=prompt)]])
    answer = response.generations[0][0].text.strip()
    logger.info(f"Generated natural answer: {answer}")
    return answer
