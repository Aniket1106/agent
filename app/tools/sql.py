import json
import re
import os
import MySQLdb
from dotenv import load_dotenv
from langchain_google_genai import ChatGoogleGenerativeAI    
from langchain_core.messages import HumanMessage
from app.tools.mongo_data import mongo_data,collection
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



async def generate_sql_prompt(schema: dict, extracted_ids: list, user_query: str, id_key_name: str, table_name: str) -> str:
    schema_str = json.dumps(schema)
    ids_str = ", ".join(f"'{id_}'" for id_ in extracted_ids) if extracted_ids else "''"

    column_map = {
        "id_classroom_training": "training_id",
        "id_programme": "programme_id",
    }
    mysql_column = column_map.get(id_key_name, id_key_name)

    prompt = f"""
You are a SQL expert.

Given this MySQL database schema:
{schema_str}

User query:
\"\"\"{user_query}\"\"\"

The data should be fetched from the table `{table_name}`.

Instructions:
- If the user's question relates to 'class', 'classroom', or 'training', you must:
  - Use the identifier 'id_classroom_training' and filter on the column 'training_id'.
  - Use the list of IDs: [{ids_str}] as filter values.
  - Prefer the column 'training_datetime' or any datetime column to find upcoming trainings and we have to give the latest date and if there is no response, we should return a message indicating that no upcoming trainings were found.
- Otherwise, use the identifier '{id_key_name}' mapped to MySQL column '{mysql_column}' and filter using the values [{ids_str}].

IMPORTANT: Return ONLY the raw SQL query text.
Do NOT include any markdown, code fences (```), or explanations.
Return plain, executable SQL only.
"""
    return prompt


async def generate_sql_query(prompt: str, max_retries=3) -> str:
    for attempt in range(max_retries):
        response = await llm_sql.agenerate([[HumanMessage(content=prompt)]])
        sql = response.generations[0][0].text.strip()

        # Clean markdown fences if any
        sql = re.sub(r"^```sql\s*", "", sql, flags=re.IGNORECASE)
        sql = re.sub(r"^```", "", sql)
        sql = re.sub(r"```$", "", sql)
        sql = sql.strip().rstrip(";")

        if "select" in sql.lower() and "from" in sql.lower():
            return sql
        else:
            logger.warning(f"Warning: generated SQL looks incomplete or invalid, retrying ({attempt+1}/{max_retries})...")

    raise ValueError("Failed to generate a valid SQL query after retries.")


async def generate_natural_answer(user_query: str, columns: list, rows: list) -> str:
    preview = {
        "columns": columns,
        "rows": rows[:5]
    }
       # ✅ Automatically fetch today's date
    today_date = datetime.now().strftime("%d-%m-%Y")
    prompt = f"""
You are an assistant.

Given the user's question:
\"\"\"{user_query}\"\"\"

And this SQL query result preview:
```json
{json.dumps(preview, indent=2,default=str)}
```

And today's date:
\"\"\"{today_date}\"\"\"

Please provide a clear, concise, human-readable answer summarizing the result.
Do not include raw table data, just a natural language response.
Also understand the query and return answer as proper way that you explain it.
using the today date {today_date} compare the results with today's date and provide a summary.
Use proper answer formating using Nouns,Adverbs,Adjectives,Past,future,present tense.

"""
    response = await llm_sql.agenerate([[HumanMessage(content=prompt)]])
    answer = response.generations[0][0].text.strip()
    logger.info(f"Generated natural answer: {answer}")
    return answer
