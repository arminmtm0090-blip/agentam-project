from typing import List, Optional
from pydantic import BaseModel, Field


class ExamQuestion(BaseModel):
    number: int
    score: float
    question_type: str
    question: str
    answer: str


class ExamResult(BaseModel):
    course_name: str
    total_score: float
    summary_topics: List[str]
    questions: List[ExamQuestion]
    model_used: str = "demo"


class GlossaryItem(BaseModel):
    term: str
    definition: str


class DifficultConcept(BaseModel):
    concept: str
    explanation: str


class EducationalContentResult(BaseModel):
    course_name: str
    level: str
    simple_summary: str
    technical_summary: str
    difficult_concepts: List[DifficultConcept]
    examples: List[str]
    exam_tips: List[str]
    glossary: List[GlossaryItem]
    model_used: str = "demo"


class PeerIntegrationRequest(BaseModel):
    peer_name: str = Field(..., min_length=1)
    endpoint_url: Optional[str] = ""
    payload_text: str = Field(..., min_length=1)


class PomodoroLogRequest(BaseModel):
    mode: str = "focus"
    minutes: int = 25


class CalendarNoteRequest(BaseModel):
    note_date: str
    title: str = Field(..., min_length=1)
