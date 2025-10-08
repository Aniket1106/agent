from fastapi import APIRouter, HTTPException
from app.routers.models import WhatsappRequest, WhatsappResponse
from uuid import uuid4
import datetime
import logging
from app.db.db import convo_collection, message_collection
from app.tools.Agent_tool import run_agent  # agent handles MCP
import json
import os
import MySQLdb
from datetime import datetime
logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.DEBUG)  # enable debug logging
router = APIRouter()



MYSQL_HOST = os.getenv("MYSQL_HOST")
MYSQL_PORT = int(os.getenv("MYSQL_PORT"))
MYSQL_USERNAME = os.getenv("MYSQL_USERNAME")
MYSQL_PASSWORD = os.getenv("MYSQL_PASSWORD")
MYSQL_DATABASE = os.getenv("MYSQL_DATABASE")
TABLE_NAME = os.getenv("TABLE_NAME")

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


@router.post("/whatsapp", response_model=WhatsappResponse)
async def unified_chat_endpoint(request: WhatsappRequest):
    if not request.id_student_course:
        raise HTTPException(status_code=400, detail="Missing id_student_course")

    query_input = request.query.strip()
    if not query_input:
        raise HTTPException(status_code=400, detail="Query cannot be empty")
    

    
    

    



    convo_id = request.convo_id or str(uuid4())

    # Save conversation if new
    if not request.convo_id:
        convo_doc = {
            "_id": convo_id,
            "title": query_input[:80],
            "created_at": datetime.utcnow(),
            "id_student_course": request.id_student_course,
            "first_name": request.first_name,
            "last_name": request.last_name,
            "email": request.email,
            "programme_title": request.programme_title,
            "programme_code": request.programme_code
        }
        await convo_collection.insert_one(convo_doc)

    # Save user message
    await message_collection.insert_one({
        "convo_id": convo_id,
        "id_student_course": request.id_student_course,
        "role": "user",
        "message": query_input,
        "timestamp": datetime.utcnow()
    })
    logger.debug(f"💬 User message saved: {query_input}")

    # Run agent
    try:
        result = await run_agent(request.query.strip(), convo_id, request.id_student_course)

        if isinstance(result, dict):
            answer = str(result.get("answer", ""))
            coaching_sessions = result.get("coaching_sessions", [])
            logger.info(f"result from route coaching_sessions: {coaching_sessions}")
        else:
            answer = str(result)
            coaching_sessions = []

    except Exception as e:
        logger.exception("❌ Error while running agent")
        raise HTTPException(status_code=500, detail=str(e))

    return {
        "convo_id": convo_id,
        "id_student_course": request.id_student_course,
        "answer": answer,
        "coaching_sessions": coaching_sessions
    }
