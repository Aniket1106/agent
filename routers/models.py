from pydantic import BaseModel
from typing import Optional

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

from pydantic import BaseModel

class HistorySummaryRequest(BaseModel):
    id_student_course: str  # also known as uid

class HistorySummaryResponseItem(BaseModel):
    convo_id: str
    title: str


