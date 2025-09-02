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
\"\"\"{user_query}\"\"\"Understand the context and requirements of the query.

Identifiers:
- Mongo keys: {id_key_name}
- Mapped SQL columns: {mysql_columns}
- Extracted ID values: {extracted_ids}


Rules:
1. Understand the User query and generate the SQL based on the extracted IDs and mapped columns.
2. When the Question is about classroom training, use the `view_classroom_training` table.
3. If the Query is based on Classroom date filtering, use the `training_datetime` column for searching the date
4. If the question is about Coaching session use the `view_sms_session` table.
5. In Coaching session related question use current_date filter:
    Start_date >= CURRENT_DATE
    Start_date <= CURRENT_DATE 
    For filtering out the dates
5.SQL Query Generation Rules:
   - Always include `(cohort_code IN (<values>))` AND `(id_action IN (<values>))` AND `(course_code IN (<values>))` if applicable.
   - Use the extracted IDs in the WHERE clause.
   - Wrap OR conditions in parentheses.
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
        

    


async def generate_natural_answer(user_query: str, columns: list, rows: list) -> str:
    preview = {
        "columns": columns,
        "rows": rows
    }
    logger.info(f"SQL query result preview: {json.dumps(preview,default=str)}")
       # ✅ Automatically fetch today's date
    today_date = datetime.now().strftime("%d-%m-%Y")
    print(f"Today's date is: {today_date}")
    prompt = f"""
You are a helpful assistant.

User Query:
\"\"\"{user_query}\"\"\"

SQL Query Result Preview:
```json
{json.dumps(preview, default=str)}
Today's Date: {today_date}

Instructions:

Extract all session dates and times from the result.

Compare each session date with today's date ({today_date}).

Apply these rules:

Ignore sessions that are earlier than today.

If there are future sessions, pick the earliest upcoming one and respond:
"The next classroom is on <date> at <time>."

If no future sessions exist:
• If there are past sessions, respond:
"Your last classroom was on <date> at <time>."
• If no sessions exist at all, respond:
"There is no classroom scheduled for you."

Always respond in a natural, concise way.
similarly for Coaching sessions.

Do NOT include raw JSON, SQL, or technical details in the answer.

---

### 🔹 Example Outputs
- If **today = 02-09-2025** and sessions are  
  05-07-2025, 08-08-2025, 12-08-2025, 29-08-2025 →  
   *“Your last classroom was on 29-08-2025 at 15:00.”*  

- If sessions include a future date, e.g. 10-09-2025 →  
   *“The next classroom is on 10-09-2025 at 15:00.”*  

- If no sessions at all →  
   *“There is no classroom scheduled for you.”*  

"""

    response = await llm_sql.agenerate([[HumanMessage(content=prompt)]])
    answer = response.generations[0][0].text.strip()
    logger.info(f"Generated natural answer: {answer}")
    return answer