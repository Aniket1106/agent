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
    SQL_SCHEMA = json.dumps(schema, indent=2)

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
- SQL schema : {SQL_SCHEMA}.
- Understand the schema for better query generation.
- User query : {user_query}
- Understand the query and the context in what is user asking for.

Identifiers:
- Mongo keys: {id_key_name}
- Mapped SQL columns: {mysql_columns}
- Extracted ID values: {extracted_ids}


Use the Mapped SQL columns and Extracted ID values to generate the SQL queries.

Rules for Classroom Queries or Training Queries:

1. Always filter using `training_id` with the Extracted ID values.
   Example: `WHERE training_id IN (<Extracted IDs>)`.
2. Don't Use Current_Date filter at all in this!.   
3. Understand the user query context and generate the proper sql queries based on Mongo keys, Mapped SQL columns and Extracted ID values.
4. Use date filter properly based on the user query.
5. User query related to the classroom regarding date should use training_datetime to generate the sql query.
6. Always fetch 'product_name' also.
7. Don't Use the `LIMIT` clause in the SQL queries.
 



Rules for Coaching Session Queries:

1. Understand the user query context and generate the proper sql queries based on extracted IDs and mapped columns.
2. Use date and CURRENT_DATE filter properly based on the user query.
4. Always include `cohort_code = (<values>)` AND (`(id_action IN (<values>))` OR `(course_code IN (<values>))`) if applicable.
5. Always use "type" = coaching
6. Always fetch 'title' .
7. Always fetch 'start_time' .
8. Always fetch 'start_date' .

example:-
user_query:-When was my Coaching Session?
sql query:- select start_date, start_time, title
from view_classroom_trainings
where cohort_code = 'your_cohort_code'
  and (id_action IN ('your_id_action') OR course_code IN ('your_course_code'))
  and type = 'coaching';
  and start_date <= CURRENT_DATE

Rules for Induction Queries:
example: When is my Induction? 
         -In this query context is for current data and future data.
         When was my induction?
         -In this the query context is for past data.
1. Understand the user query context and generate the proper sql queries based on extracted IDs and mapped columns.
2. Use date and CURRENT_DATE filter properly based on the user query.
3. Always include `(cohort_code = (<values>))` AND `(id_session IN (<values>))`
4. Always use "type" = induction
5. Always fetch 'title'.
6. Always fetch 'start_time'.
7. Always fetch 'start_date'.
8. Use Current_Date filter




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
    logger.info(f"rows: {rows}")
    # Convert rows into a readable table-like string for the prompt
    row_strs = []
    for row in rows:
        row_items = [f"{col}: {val}" for col, val in zip(columns, row)]
        row_strs.append("{ " + ", ".join(row_items) + " }")
    session_data_str = "[\n  " + ",\n  ".join(row_strs) + "\n]"
    logger.info(f"[NATURAL_ANSWER] Session data for prompt:\n{session_data_str}")
    
    prompt = f"""

You are a e-careers natural responsing agent who understand the context of query and the data which we have and response with context and natural response.

user_query: {user_query}
data: {session_data_str}
today's date: {today_date_str}

Understand the user_query and it's intention and grammar.


Rules:
1. Understand the user_query, data and today's date context to generate the natural response based on the data.
2. You need to give the proper answering with proper context and don't need to provide extra information.
3.Dont Include sentences like:
  - Based on the query.
  - Let me explain.
4. If the data has dates:
   - If the user query asks for "last", "previous", or "past", select the **most recent date strictly before today's date**.
     - If no such date exists, respond: "You don’t have any past classroom sessions yet."
   - If the user query asks for "next", "upcoming", or "future", select the **nearest date strictly after today's date**.
     - If no such date exists, respond: "You don’t have any upcoming classroom sessions scheduled."
5. Always compare dates against today's date and classify them as past, present, or future accordingly.

6.When answering Don't mention the today's date.
7.Understand the user query and data for better understanding to give answer in friendly manner.
8.If the data[] is empty then provide the answer based on User Query context in friendly manner.
9.Date format should be readable (e.g., "March 1, 2023") and Time format should be in 12-hour format (e.g., "2:00 PM").

Answer Formating:
- Provide clear, concise, structured answers.
- **Bold** key terms and action points.
- Understand the Query and Use the Proper TYPE as per the User query and context.
- Don't Mention Today's Date in answer.

If the User Query is unclear, ambiguous, or missing details,
do not generate a Mongo/SQL query.
Instead, ask a **clarifying question** to gather the missing information
before proceeding.




***Follow the Rules Strictly***
"""

    # Call your LLM
    response = await llm_sql.agenerate([[HumanMessage(content=prompt)]])
    answer = response.generations[0][0].text.strip()
    
    return answer