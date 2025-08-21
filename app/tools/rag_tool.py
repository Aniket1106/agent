import datetime
import logging
import traceback
import asyncio
from fastapi import HTTPException
from app.db.db import message_collection
from app.Utils.prompt import prompt,live_data_prompt
from app.Utils.serpapi_question import generate_search_query
from app.Utils.llm_chain import llm
from app.Utils.vector_store import init_vector_store
from langchain_core.tools import tool
import json
from app.tools.chat_history import build_chat_memory
from serpapi import GoogleSearch   # ✅ External search
import os
from dotenv import load_dotenv  
load_dotenv()
serpapi_key = os.getenv("SERPAPI_KEY")
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)
today_date = datetime.date.today()

vs = init_vector_store()
if not vs:
    logger.error("❌ RAG Vector store initialization failed.")
    raise HTTPException(status_code=503, detail="Vector store not initialized.")
retriever = vs.as_retriever(search_type="similarity", search_kwargs={"k": 5})

@tool
async def rag(json_params: str) -> str:
    """
    RAG (Retrieval-Augmented Generation) tool for processing queries.
    Includes debug logging for tracing issues.
    """
    try:
        params = json.loads(json_params)
        convo_id = params.get("convo_id")
        id_student_course = params.get("id_student_course")
        query_input = (params.get("query_input") or "").strip()
        chat_memory = await build_chat_memory(convo_id)
        logger.debug(f"📝 Parsed JSON params: {params}")
    except Exception:
        logger.error("❌ Failed to parse JSON payload.")
        raise HTTPException(status_code=400, detail="Invalid JSON payload for RAG tool.")

    if not vs:
        logger.error("❌ RAG Vector store not initialized")
        raise HTTPException(status_code=503, detail="Vector store not initialized.")

    if not query_input:
        logger.warning("⚠️ Empty query_input for RAG tool")
        raise HTTPException(status_code=400, detail="query_input cannot be empty.")

    try:
        # ----------------------------
        # 1. Run Internal + Search Query Generation in Parallel
        # ----------------------------
        docs_task = asyncio.create_task(retriever.ainvoke(query_input))  # async Pinecone retrieval
        search_query_task = asyncio.create_task(generate_search_query(query_input, chat_memory, ""))  

        # Wait for internal docs first (fast)
        docs = await docs_task
        context_text = "\n\n".join([doc.page_content for doc in docs]) if docs else ""
        file_name = docs[0].metadata.get("file_name", "unknown_file") if docs else "unknown_file"
        logger.debug(f"🔍 Retrieved {len(docs)} internal documents.")

        # ----------------------------
        # 2. Decide if External Data Needed
        # ----------------------------
        live_data_resp = live_data_prompt(query_input, chat_memory, context_text)
        decision_task = asyncio.create_task(llm.ainvoke(live_data_resp))  # async call

        # Wait for both decision + search query
        decision_resp, search_query = await asyncio.gather(decision_task, search_query_task)

        raw_output = getattr(decision_resp, "content", None) or getattr(decision_resp, "output_text", "")
        decision = raw_output.strip().upper()
        needs_live_data = decision == "YES"
        logger.debug(f"🤖 LLM decision: {needs_live_data}, Search query: {search_query}")

        # ----------------------------
        # 3. External Search (only if needed)
        # ----------------------------
        external_context = ""
        if serpapi_key and needs_live_data:
            async def fetch_serpapi(query):
                loop = asyncio.get_event_loop()
                return await loop.run_in_executor(None, lambda: GoogleSearch({"q": query, "api_key": serpapi_key, "num": 5}).get_dict())

            try:
                results = await fetch_serpapi(search_query)
                snippets = []
                if "organic_results" in results:
                    for r in results["organic_results"]:
                        snippet = r.get("snippet") or r.get("title") or ""
                        if snippet:
                            snippets.append(f"{snippet}\nLink: {r.get('link', '')}")
                external_context = "\n\n".join(snippets) if snippets else "No relevant external knowledge found."
            except Exception as e:
                logger.error(f"❌ SerpAPI failed: {e}")
                external_context = "External search failed."
        else:
            logger.info("ℹ️ Skipping external search for this query.")

        # ----------------------------
        # 4. Merge Contexts
        # ----------------------------
        if needs_live_data:
            combined_context = f"[External Knowledge]\n{external_context}\n\n"
        else:
            combined_context = f"[Internal Study Notes]\n{context_text}\n\n"

        logger.debug(f"📚 Combined context: {combined_context[:1000]}")

        # ----------------------------
        # 5. Final LLM Prompt
        # ----------------------------
        enhanced_prompt = prompt(file_name, combined_context, chat_memory, query_input)
        response = await llm.ainvoke(enhanced_prompt)
        answer = getattr(response, "content", str(response)) or "I couldn't generate a proper response."

        # ----------------------------
        # 6. Save Answer
        # ----------------------------
        await message_collection.insert_one({
            "convo_id": convo_id,
            "id_student_course": id_student_course,
            "role": "assistant",
            "message": answer,
            "timestamp": datetime.datetime.utcnow()
        })

        return answer

    except Exception as e:
        logger.error("💥 [RAG] Error occurred")
        logger.error(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"RAG error: {e}")
    