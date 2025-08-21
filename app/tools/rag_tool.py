import datetime
import logging
import traceback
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
        # 1. Internal Vector Search
        # ----------------------------
        docs = retriever.get_relevant_documents(query_input)
        context_text = ""
        file_name = "unknown_file"
        logger.debug(f"🔍 Retrieved {len(docs)} internal documents.")

        if docs:
            context_text = "\n\n".join([doc.page_content for doc in docs])
            file_name = docs[0].metadata.get("file_name", "unknown_file")
        else:
            logger.warning("⚠️ [RAG] No relevant internal documents found.")

        # ----------------------------
        # 2. Dynamic External Data Check
        # ----------------------------
        live_data_resp = live_data_prompt(query_input, chat_memory, context_text)
        logger.debug(f"💡 Live data prompt sent to LLM: {live_data_resp}")

        live_select = await llm.ainvoke(live_data_resp)
        raw_output = getattr(live_select, "content", None) or getattr(live_select, "output_text", "")
        decision = raw_output.strip().upper()
        logger.debug(f"🤖 LLM decision on live data need: '{decision}'")
        needs_live_data = decision == "YES"

        # ----------------------------
        # 3. External SerpAPI Search (if needed)
        # ----------------------------
        search_query = await generate_search_query(query_input, chat_memory, context_text)
        logger.info(f"🔎 SerpAPI search query: {search_query}")

        external_context = ""
        snippets = []

        if serpapi_key and needs_live_data:
            logger.info("🌍 Fetching external context from SerpAPI...")
            try:
                search = GoogleSearch({"q": search_query, "api_key": serpapi_key, "num": 5})
                results = search.get_dict()
                logger.debug(f"📦 Raw SerpAPI results: {json.dumps(results, indent=2)[:1000]}")  # show first 1k chars
                if "organic_results" in results:
                    for r in results["organic_results"]:
                        snippet = r.get("snippet") or r.get("title") or ""
                        if snippet:
                            snippets.append(f"{snippet}\nLink: {r.get('link', '')}")
                external_context = "\n\n".join(snippets) if snippets else "No relevant external knowledge found."
            except Exception as e:
                logger.error(f"❌ SerpAPI search failed: {e}")
                external_context = "External search failed."
        else:
            logger.info("ℹ️ Skipping external search for this query.")
            

        # ----------------------------
        # 4. Merge Contexts
        # ----------------------------
        if needs_live_data:
            combined_context = f"[External Knowledge]\n{external_context}\n\n" if external_context else "No relevant external knowledge found."
        else:
            combined_context = f"[Internal Study Notes]\n{context_text}\n\n" if context_text else "No relevant internal knowledge found."

        logger.debug(f"📚 Combined context: {combined_context[:1000]}")  # log first 1k chars

        # ----------------------------
        # 5. LLM Prompt
        # ----------------------------
        enhanced_prompt = prompt(file_name, combined_context, chat_memory, query_input)
        logger.debug(f"💬 Enhanced prompt sent to LLM: {enhanced_prompt[:1000]}")
        response = await llm.ainvoke(enhanced_prompt)
        answer = getattr(response, "content", str(response))
        logger.debug(f"✅ LLM response: {answer}")

        if not answer:
            logger.warning("⚠️ [RAG] LLM response is empty.")
            answer = "I couldn't generate a proper response."

        # ----------------------------
        # 6. Save answer in MongoDB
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
    