from pydantic import BaseModel
from typing import Optional
from pydantic import BaseModel, Field, validator
from datetime import datetime
from typing import List, Dict, Union, Optional,Any
from typing_extensions import TypedDict, Annotated
from langgraph.graph.message import add_messages
from typing import List, Dict

   


class ChatRequest(BaseModel):
    query: str
    id_student_course: str
    first_name: str
    last_name: str
    email: str
    programme_title: str
    programme_code: str
    convo_id: Optional[str] = None  # ✅ Optional for first message


class ChatResponse(BaseModel):
    answer: str
    convo_id: str
    id_student_course: str
    coaching_sessions: List[Dict[str, Any]] = []
    
 


# --- Messages model for state integration ---
class Message(BaseModel):
    role: str = Field(..., description="Message role", pattern="^(user|assistant)$")
    content: str = Field(..., description="Message content", min_length=1)


# --- State using ChatRequest messages ---
class State(TypedDict):
    messages: Annotated[List[Message], add_messages]
