def init_chat():
    # No-op for FastAPI; chat history is managed per request/session
    pass

# chat.py

# For demo: global chat history (in-memory, not persistent)
chat_history = []

def get_chat_history():
    return chat_history.copy()

def add_to_chat_history(role, content):
    chat_history.append({"role": role, "content": content})

def clear_chat_history():
    chat_history.clear()
