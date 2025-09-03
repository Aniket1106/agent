import json
import re
import os
import MySQLdb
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
        "course_code": "course_code",
        "id_session": "id_session"
    }

    # Map the key(s)
    if isinstance(id_key_name, list):
        mysql_columns = [column_map.get(key, key) for key in id_key_name]
    else:
        mysql_columns = [column_map.get(id_key_name, id_key_name)]

    
    prompt = f"""

- You are E-carrers AI expert who handles MYSQL Strutured Database.
- You are expert in Creating the SQL Queries response by understand the query and context.
- Here is the relevant Schema context of the database tables view_sms_sessions and view_classroom_trainings:
- Understand the schema for better query generation: {schema_str}.
- Understand the query and the context in which user is asking the : {user_query} 

Identifiers:
- Mongo keys: {id_key_name}
- Mapped SQL columns: {mysql_columns}
- Extracted ID values: {extracted_ids}


Rules for Classroom Quries or Training:

1. Understand the user query context and generate the proper sql queries based on extracted IDs and mapped columns.
2. Use date filter properly based on the user query.
3. user query related to the classroom regarding date should use training_datetime to generate the sql query.
4. Always fetch 'product_name' also.
5. Don't Use the `LIMIT` clause in the SQL queries.
6. Don't Use Date Filters at all example: CURRENT_DATE


Rules for Coaching Session Queries:

1. Understand the user query context and generate the proper sql queries based on extracted IDs and mapped columns.
2. Use date filter properly based on the user query.
3. Always include `cohort_code = (<values>)` AND (`(id_action IN (<values>))` OR `(course_code IN (<values>))`) if applicable.
4. Always use "type" = coaching
5. Always fetch 'title' also.
6. Always fetch start_time also.


Rules for Induction Queries:

1. Understand the user query context and generate the proper sql queries based on extracted IDs and mapped columns.
2. Use date filter properly based on the user query.
3. Always include `(cohort_code = (<values>))` AND `(id_session IN (<values>))
4. Always use "type" = induction
5. Always fetch 'title' also.
6. Always fetch 'start_time' also.


***
This is one example don't generate exact query like this.
Example: When is my next Exam date:

SELECT start_date
FROM X
WHERE exam = 'x'
  AND start_date >= CURRENT_DATE
ORDER BY start_date ASC
LIMIT 1;
***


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
        

    



async def generate_natural_answer(user_query: str, columns: list, rows: list) -> str:
    """
    Generate a natural answer for the user's query about classroom or coaching sessions.
    Instead of parsing JSON, inject the raw SQL result directly into the LLM prompt.
    """
    today_date_str = datetime.now().strftime("%d-%m-%Y")

    # Convert rows into a readable table-like string for the prompt
    row_strs = []
    for row in rows:
        row_items = [f"{col}: {val}" for col, val in zip(columns, row)]
        row_strs.append("{ " + ", ".join(row_items) + " }")
    session_data_str = "[\n  " + ",\n  ".join(row_strs) + "\n]"
    logger.info(f"[NATURAL_ANSWER] Session data string: {session_data_str}")
    logger.info(f"[NATURAL_ANSWER] Session data for prompt: {session_data_str}")
    prompt = f"""

You are a e-careers natural responsing agent who understand the context of query and the data which we have and response with context and natural response.

user query: {user_query}
data: {session_data_str}
today's date: {today_date_str}


Rules:

1. Understand the user query and data and today's date context to generate the natural response.
2. You need to give the proper answering with proper context and don't need to provide extra information.
3.Dont Include sentences like:
  - Based on the query.
  - Let me explain.

4.Understand the user query and data for better understanding to give answer in friendly manner.
5.If the data[] is empty then provide the answer based on User Query context in friendly manner.



Answer Formating:
- Provide clear, concise, structured answers.
-**Bold** key terms and action points.
Understand the Query and Use the Proper TYPE as per the User query and context.  

If the User Query is unclear, ambiguous, or missing details, 
do not generate a Mongo/SQL query.  
Instead, ask a **clarifying question** to gather the missing information 
before proceeding.




***Follow the Rules Strictly***
"""

    # Call your LLM
    response = await llm_sql.agenerate([[HumanMessage(content=prompt)]])
    answer = response.generations[0][0].text.strip()
    logger.info(f"[NATURAL_ANSWER] Generated answer: {answer}")
    return answer