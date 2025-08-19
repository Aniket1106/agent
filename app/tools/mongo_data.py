# This file contains functions for interacting with MongoDB. Fetching the student journey document.and answer to user query.
#Only MongoDB functions are included here.
import os
import json
import re
from dotenv import load_dotenv
from motor.motor_asyncio import AsyncIOMotorClient
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_core.messages import HumanMessage
from fastapi import HTTPException
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

load_dotenv()

# MongoDB config
MONGO_URI = os.getenv("MONGO_URI")
MONGO_DB = os.getenv("MONGO_DB")
MONGO_COLLECTION = os.getenv("MONGO_COLLECTION")

client = AsyncIOMotorClient(MONGO_URI)
db = client[MONGO_DB]
collection = db[MONGO_COLLECTION]  # ✅ make sure this is here at the top level



GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY")



llm_mongo = ChatGoogleGenerativeAI(
    model="gemini-2.0-flash",
    temperature=0,
    google_api_key=GOOGLE_API_KEY,
)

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


async def fetch_journey_doc(id_student_course: str) -> dict:
    query = {"id_student_course": int(id_student_course)} if id_student_course.isdigit() else {"id_student_course": id_student_course}
    doc = await collection.find_one(query)
    if not doc:
        doc = await collection.find_one({"id_student_course": str(id_student_course)})
    return doc or {}


async def mongo_data(id_student_course: str, user_query: str) -> dict:
    journey_doc = await fetch_journey_doc(id_student_course)
    if not journey_doc:
        return {}

    journey_json_str = json.dumps(journey_doc, default=str)

    prompt = f"""
You are an intelligent query routing and answer generation agent.

You have access to:
1. MongoDB collection `student_programme_journey`
   - Contains: overall programme status, current step, list of all actions, future events.
2. MySQL table `{TABLE_NAME}`
   - Contains: training dates, times, venues for classroom sessions.

USER QUERY:
\"\"\"{user_query}\"\"\" 

STUDENT JOURNEY JSON:
{journey_json_str}

Important:
- Only consider the **current action** (`current_action`) and **all future actions** in the `actions[]` list.
- **Ignore any past/completed actions** before the current action.

Decision and extraction rules:
---
**TYPE 1 — Programme Journey Status**
Trigger when query asks: 
- "Where am I with the program?"
- "How much more to learn?"
- "What step am I on?"
Steps:
1. Look at `current_action`.
2. Find the action in `actions[]` whose `id_action` matches `current_action`.
3. Extract the action's name/title and description if present.
4. Respond in a human-readable sentence like: "You are currently at the '<Stage Name>' stage. <Description>"

Output:
{{
  "source": "MONGO_ONLY",
  "answer": "<human-readable programme stage>"
}}

---
**TYPE 2 — Upcoming Programme Events**
Trigger when query asks:
- "What is the next coming on my program?"
- "What is the next event in my programme?"
Steps:
1. From `actions[]`, consider only actions **after the current action**.
2. Pick the next immediate action and its details.
3. Respond in a human-readable sentence like: "Your next programme step is '<Stage Name>' scheduled after your current stage."

Output:
{{
  "source": "MONGO_ONLY",
  "answer": "<human-readable next step>"
}}

---
**TYPE 3 — Classroom Training Info**
Trigger when query asks:
- "When is my next class?"
- "Where is my training?"
- "What time is my next classroom?"
Steps:
1. From `actions[]`, consider only actions **current and after**.
2. Identify the latest action containing `id_classroom_training` relevant to the query.
3. Extract the list of unique `id_classroom_training` values.
4. Pass them to MySQL for schedule lookup.

Output:
{{
  "source": "SQL_REQUIRED",
  "id_key": "id_classroom_training",
  "ids": ["id1", "id2"]
}}

---
**TYPE 4 — Exam Information**
Trigger when query asks:
- "When is my exam scheduled?"
- "What is my exam date?"
- "Can I retake my exam?"
- "Do I have a voucher?"
- "What is my exam result?"
- "Is my certificate valid?"
Steps:
1. Consider the **current action** or relevant exam action in `actions[]`.
2. Extract exam-related fields:
   - `exam_available_from`
   - `exam_tentative_date`
   - `fullPaid`
   - `certificate`
   - `certificate_expiry_date`
   - `certificate_issue_date`
   - `exam_certificate_url`
   - `is_valid_certificate_url`
   - `exam_score`
   - `result`
   - `exam_assigned_on`
   - `exam_voucher_code`
   - `voucher_code`
   - `voucher_generated`
   - `retake_allowed`
3. Convert into a **human-readable answer** based on the user query.

Examples:
- "When is my exam?" → "Your exam is scheduled on <exam_tentative_date>."
- "What is my exam result?" → "You scored <exam_score> and your result is <result>."
- "Can I retake my exam?" → "Retake allowed: <retake_allowed>."
- "Do I have a voucher?" → "Voucher code: <voucher_code> (Generated: <voucher_generated>)"
- "Is my certificate valid?" → "Certificate valid: <is_valid_certificate_url>."

Output:
{{
  "source": "MONGO_ONLY",
  "answer": "<human-readable exam info>"
}}

---
Only return valid JSON in one of the above formats.
Do not include explanations or extra keys.
"""

    response = await llm_mongo.agenerate([[HumanMessage(content=prompt)]])
    answer = response.generations[0][0].text.strip()
    if not answer:
        logger.warning("⚠️ [MONGO] LLM response is empty.")

    # Extract JSON from LLM output
    match = re.search(r"\{[\s\S]*\}", answer)
    if match:
        answer = match.group(0)

    try:
        json_output = json.loads(answer)
        if json_output.get("ids"):
            json_output["ids"] = list(dict.fromkeys(json_output["ids"]))  # deduplicate IDs
        return json_output
    except Exception:
        return {}
