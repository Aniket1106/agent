from app.Utils.llm_chain import llm

async def generate_search_query(query_input: str, chat_memory: dict, combined_context: str) -> str:
    """
    Generate a concise, self-contained search query dynamically.
    Uses full chat memory (summary + recent dialogue + last topic) to resolve follow-ups.
    No hardcoded rules.
    """
    last_topic = chat_memory.get("last_topic", "").strip()

    recent = chat_memory.get("recent", "").strip()

    # Build dynamic prompt for LLM to create self-contained search query
    prompt_text = f"""
You are an expert AWS assistant. A user asked: "{query_input}"

Based on the following context, rewrite this query as a **short, self-contained search query** (5-10 words) suitable for Google/SerpAPI:
- Last Mentioned Topic: {last_topic}

- Recent Chat History: {chat_memory.get('recent', '')}
- Last Mentioned Topic: {chat_memory.get('last_topic', '')}
- Recent Dialogue: {recent}
- Combined Context: {combined_context}

Instructions:
- Resolve follow-up or vague references automatically.
- Focus strictly on AWS services or technical topics.
If the "User Query" is related to the AWS then create query related to that.
Example: I want to know about private network then it should be answer related to AWS private network.
- Output ONLY the search query string. Do NOT add explanations.
- If the query is unrelated to AWS, respond with an "I'm sorry, but the information related to your query doesn't appear to be available right now. We recommend reaching out to your coach or raising it during your upcoming coaching session." and it should not execute the search.
"""
    response = await llm.ainvoke(prompt_text)
    search_query = getattr(response, "content", "") or getattr(response, "output_text", "")

    # Fallback if LLM fails: combine last topic + query dynamically
    if not search_query.strip() and last_topic:
        search_query = f"{last_topic} {query_input}"

    return search_query.strip()
