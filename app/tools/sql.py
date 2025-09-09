import json
import re
import os
import MySQLdb
from dotenv import load_dotenv
from langchain_google_genai import ChatGoogleGenerativeAI    
from langchain_core.messages import HumanMessage
from app.tools.chat_history import build_chat_memory
import logging
from datetime import datetime, timedelta




logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

load_dotenv()


GOOGLE_API_KEY1 = os.getenv("GOOGLE_API_KEY1")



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
    google_api_key=GOOGLE_API_KEY1,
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

async def generate_sql_prompt(schema: dict, extracted_ids: list, user_query: str, id_key_name, convo_id: str) -> str:
    """
    Dynamically generate SQL prompt based on schema and user query.
    Always include cohort_code in OR conditions with either id_action or course_code if present.
    """
    chat_memory = await build_chat_memory(convo_id)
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
- You are an E-Careers AI expert who handles MYSQL Structured Databases.
- You are an expert in creating SQL queries by understanding the query and its context.
- Always Understand the question does it require chat_history for context or not.
- Don't Assume ever question might be a fallback or follow-up questions.
- Only use the filters condition with the Extracted ID values and follow this strictly.
- Never hallucinate always use Mongo Key and Extracted ID Values.
- Here is the relevant schema context of the database tables view_sms_sessions for classroom and training and view_classroom_trainings for coaching and induction sessions:
- SQL schema: {SQL_SCHEMA}
- User query: {user_query}
- Understand the schema for better query generation.
Understand the Chat_memory for better context:For generating the sql query use the below chat memory:
    - Last 10 Messages: {chat_memory['recent']}
    - Last Mentioned Topic: {chat_memory['last_topic']}

Identifiers:
- Mongo keys: {id_key_name}
- Mapped SQL columns: {mysql_columns}
- Extracted ID values: {extracted_ids}

---

### Rules for Classroom Queries:
1. Always filter using `training_id` with the Extracted ID values.  
   Example: `WHERE training_id IN (<Extracted IDs>)`.
2. Use View_classroom_trainings for classroom queries and training_datetime stores the date and time of the classroom.
3. Understand the user query context and generate the proper sql queries based on Mongo keys, Mapped SQL columns and Extracted ID values.
4. Do NOT use `CURRENT_DATE` filters in classroom queries.
5. Do NOT use any date filters (`<`, `>`, `=`) or ordering (`ASC`, `DESC`) in classroom queries.
6. Always fetch `product_name` and `training_datetime`.
7. Do NOT use `LIMIT` in classroom queries.


---

---

### Rules for Training Queries:
1. Always filter using `training_id` with the Extracted ID values.  
   Example: `WHERE training_id IN (<Extracted IDs>)`.
2. Use View_classroom_trainings for classroom queries and training_datetime stores the date and time of the classroom.
3. Understand the user query context and generate the proper sql queries based on Mongo keys, Mapped SQL columns and Extracted ID values.
4. Do NOT use `CURRENT_DATE` filters in classroom queries.
5. Do NOT use any date filters (`<`, `>`, `=`) or ordering (`ASC`, `DESC`) in classroom queries.
6. Always fetch `product_name` and `training_datetime`.
7. Do NOT use `LIMIT` in classroom queries.
"


---

### Rules for Coaching Session Queries:
1. Always include:  
   `cohort_code IN (<values>) AND (id_action IN (<values>) OR course_code IN (<values>))`
2. Always use `type = 'coaching'`.
3. Always fetch: `title, start_time, start_date`.
4. Apply date filter with `CURRENT_DATE` properly:
   - For past queries → `start_date <= CURRENT_DATE`
   - For upcoming queries → `start_date >= CURRENT_DATE`
5. Use ordering:
   - For next coaching → `ORDER BY start_date ASC`
   - For last coaching → `ORDER BY start_date DESC`
6. Understand the user query context and generate the proper sql queries based on Mongo keys, Mapped SQL columns and Extracted ID values.   

---

### Rules for Induction Queries:
1. Always include:  
   `cohort_code IN (<values>) AND id_session IN (<values>)`
2. Always use `type = 'induction'`.
3. Always fetch: `title, start_time, start_date`.
4. Apply date filter with `CURRENT_DATE` properly:
   - For past queries → `start_date <= CURRENT_DATE`
   - For upcoming queries → `start_date >= CURRENT_DATE`
5. Use ordering:
   - For next induction → `ORDER BY start_date ASC`
   - For last induction → `ORDER BY start_date DESC`
6. Understand the user query context and generate the proper sql queries based on Mongo keys, Mapped SQL columns and Extracted ID values.    

---

### General Guidelines:
- Never hallucinate fields not present in the schema.
- Always base the SQL query strictly on provided schema, Mongo keys, and Extracted ID values.
- Use proper date logic depending on whether the user is asking about past or future events.

---

### Example (DO NOT copy exactly, only follow logic):
User query: *When is my next Exam date?*

```sql
SELECT start_date
FROM exam_sessions
WHERE exam_type = 'final'
  AND start_date >= CURRENT_DATE
ORDER BY start_date ASC;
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

# -------------------------------
# LLM Natural Answer Generator
# -------------------------------
async def generate_natural_answer(user_query: str, columns: list, rows: list) -> str:
    """
    Generate a natural answer for the user's query about classroom or coaching sessions.
    Converts Python datetime/timedelta objects into readable strings for LLM consumption.
    """

    # 1. Today's date for temporal reasoning
    today = datetime.now().date()
    today_date_str = today.strftime("%d-%m-%Y")

    # 2. Convert DB rows into human-readable dictionaries
    session_data = []
    for row in rows:
        session_dict = {}
        for col, val in zip(columns, row):
            if isinstance(val, datetime):   # full datetime
                val = val.strftime("%B %d, %Y %I:%M %p")
            elif isinstance(val, timedelta):  # time offset
                val = (datetime.min + val).strftime("%I:%M %p")
            elif hasattr(val, "strftime"):  # date object
                val = val.strftime("%B %d, %Y")
            session_dict[col] = val
        session_data.append(session_dict)

    # 3. Convert sessions into JSON string for clarity
    session_data_str = json.dumps(session_data, indent=2)
    logger.info(f"[NATURAL_ANSWER] Session data for LLM: {session_data_str}")

    # 4. LLM prompt with strict rules
    prompt = f"""
You are an e-careers natural response agent. You understand the user's query, session data, and today's date, 
and you respond naturally and concisely.

User query: {user_query}
Session data: {session_data_str}
Today's date: {today_date_str}

Instructions:
1. Identify temporal intent from the query (e.g. "last", "previous", "past", "next", "upcoming", "future").
2. Use proper grammar and punctuation with Verbs, Nouns, Adjectives, Adverbs.
3. Compare each session's date and time with today's date:
   - Past: session_date < today
   - Future: session_date > today
   - Present: session_date == today (check time if available).
4. Always include session title or product name in the answer.
5. If start and end time are available, include both.
6. Respond in a **friendly and concise way**, highlighting key info in **bold**.
7. Format dates as "Month Day, Year" and times in 12-hour format with AM/PM.
8. If no past sessions exist, say: "You don’t have any past classroom sessions yet."
9. If no upcoming sessions exist, say: "You don’t have any upcoming classroom sessions scheduled."
10. Do not mention today's date explicitly in the answer.
11. If the data is empty, respond based on query context in a helpful way.
12. Always give the most relevant and logical answer based on the query.
13. Don't use "Based on your query" and "OK. I understand" and Don't use other similar phrases in Answers.

***Follow these rules strictly.***
"""

    # 5. Call LLM for natural answer
    response = await llm_sql.agenerate([[HumanMessage(content=prompt)]])
    answer = response.generations[0][0].text.strip()
    return answer