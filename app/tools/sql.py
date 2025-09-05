import json
import re
import os
import MySQLdb
from dotenv import load_dotenv
from langchain_google_genai import ChatGoogleGenerativeAI    
from langchain_core.messages import HumanMessage

import logging
from datetime import datetime, timedelta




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


from datetime import datetime, timedelta
import logging
from langchain_core.messages import HumanMessage

logger = logging.getLogger(__name__)

# -------------------------------
# Data Cleaning Helpers
# -------------------------------

def parse_date_flexible(date_str: str) -> datetime | None:
    """
    Parse a date string in either DD-MM-YYYY or YYYY-MM-DD format.
    Returns a datetime object or None if parsing fails.
    """
    formats = ["%d-%m-%Y", "%Y-%m-%d"]
    for fmt in formats:
        try:
            return datetime.strptime(date_str, fmt)
        except ValueError:
            continue
    return None


def parse_time_to_timedelta(time_str: str) -> timedelta | None:
    """
    Parse HH:MM (24h) string into a timedelta object.
    """
    if not time_str:
        return None
    try:
        t = datetime.strptime(time_str, "%H:%M")
        return timedelta(hours=t.hour, minutes=t.minute)
    except ValueError:
        return None


def clean_session_data(raw_data: dict) -> tuple:
    """
    Convert raw dict with date keys into (columns, rows).
    Normalizes:
      - date → datetime
      - start_time, end_time → timedelta
    """
    columns = ["date", "rec_platform", "rec_code", "start_time", "end_time"]
    rows = []

    for date_str, details in raw_data.items():
        date_obj = parse_date_flexible(date_str)
        if not date_obj:
            continue  # skip invalid dates

        start_td = parse_time_to_timedelta(details.get("start_time", ""))
        end_td = parse_time_to_timedelta(details.get("end_time", ""))

        row = [
            date_obj,
            details.get("rec_platform", ""),
            details.get("rec_code", ""),
            start_td,
            end_td,
        ]
        rows.append(row)

    rows.sort(key=lambda r: r[0])  # sort by date
    return columns, rows

# -------------------------------
# LLM Natural Answer Generator
# -------------------------------

async def generate_natural_answer(user_query: str, columns: list, rows: list) -> str:
    """
    Generate a natural answer for the user's query about classroom or coaching sessions.
    Converts Python datetime/timedelta objects into readable strings for LLM consumption.
    """
    today = datetime.now().date()
    today_date_str = today.strftime("%d-%m-%Y")
    
    # Convert rows into readable dicts
    session_data = []
    for row in rows:
        session_dict = {}
        for col, val in zip(columns, row):
            if isinstance(val, datetime):
                val = val.strftime("%B %d, %Y")
            elif isinstance(val, timedelta):
                val = (datetime.min + val).strftime("%I:%M %p")
            session_dict[col] = val
        session_data.append(session_dict)

    session_data_str = str(session_data)
    logger.info(f"[NATURAL_ANSWER] Session data for LLM: {session_data_str}")
    
    prompt = f"""
You are an e-careers natural response agent. You understand the user's query, session data, and today's date, and you respond naturally and concisely.

user_query: {user_query}
data: {session_data_str}
today's date: {today_date_str}

Instructions:
1. Understand the user query and identify temporal intent ("last", "previous", "past", "next", "upcoming", "future").
2. Compare each session's date and time with today's date:
   - past: date < today
   - future: date > today
   - present: date == today
3. Include session title or product_name in every answer.
4. If start and end time are available, include both.
5. Respond in a **friendly and concise way**, highlighting key points in **bold**.
6. Format dates as "Month Day, Year" and times in 12-hour format with AM/PM.
7. If no past sessions exist, say: "You don’t have any past classroom sessions yet."
8. If no upcoming sessions exist, say: "You don’t have any upcoming classroom sessions scheduled."
9. Do not mention today's date in the answer.
10. If the data is empty, respond based on user query context in a friendly way.
11. If the user query is unclear, ask a **clarifying question** instead of generating a SQL or Mongo query.

***Follow the rules strictly***
"""
    # Call your LLM (replace llm_sql with your LLM instance)
    response = await llm_sql.agenerate([[HumanMessage(content=prompt)]])
    answer = response.generations[0][0].text.strip()
    return answer
