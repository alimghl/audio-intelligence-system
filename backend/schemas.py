"""Domain models and the API contract. FastAPI publishes these at /openapi.json."""

from datetime import datetime
from enum import StrEnum
from typing import Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class JobStatus(StrEnum):
    QUEUED = "QUEUED"
    PROCESSING = "PROCESSING"
    DONE = "DONE"
    FAILED = "FAILED"


class _TimeSpan(BaseModel):
    """Base for anything with start/end seconds in the original audio."""

    start: float = Field(ge=0, description="Seconds from the start of the original audio")
    end: float = Field(ge=0)

    @model_validator(mode="after")
    def _end_after_start(self) -> Self:
        if self.end < self.start:
            raise ValueError("end must be >= start")
        return self


# ---------- Domain (pipeline output) ----------


class Segment(_TimeSpan):
    """One transcribed segment with timestamps."""

    id: int = Field(ge=0)
    text: str
    avg_logprob: float | None = None


class Chunk(_TimeSpan):
    """A RAG chunk: several segments merged, ready to embed and cite."""

    chunk_id: str
    text: str
    segment_ids: list[int]


class EngineInfo(BaseModel):
    name: str
    model: str
    device: str
    compute_type: str


class TranscriptResult(BaseModel):
    """Full pipeline result: returned by GET /result?format=json."""

    job_id: UUID
    language: str | None
    duration: float = Field(ge=0)
    engine: EngineInfo
    segments: list[Segment]
    chunks: list[Chunk]


# ---------- API contract ----------


class JobCreated(BaseModel):
    job_id: UUID
    status: JobStatus


class JobSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)  # build from ORM rows later

    job_id: UUID
    filename: str
    status: JobStatus
    created_at: datetime


class JobDetail(JobSummary):
    progress: float = Field(ge=0, le=1)
    stage: str | None = None
    stage_timings: dict[str, float] = Field(default_factory=dict, description="Seconds per stage")
    duration_s: float | None = None
    language: str | None = None
    error: str | None = None


class AskRequest(BaseModel):
    question: str = Field(min_length=3, max_length=500)
    top_k: int = Field(default=5, ge=1, le=20)


class Citation(_TimeSpan):
    chunk_id: str
    text: str
    score: float


class AskResponse(BaseModel):
    mode: Literal["generated", "extractive"]
    answer: str | None = Field(description="None in extractive mode (no LLM configured)")
    citations: list[Citation]


class ErrorBody(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    error: ErrorBody
