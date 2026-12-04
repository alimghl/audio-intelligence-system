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


class QualityFlag(BaseModel):
    """Something about a transcript that a person should look at."""

    code: str = Field(description="Stable identifier, e.g. too_few_words")
    severity: Literal["warning", "error"]
    message: str = Field(description="Readable explanation, safe to show to users")


class QualityMetrics(BaseModel):
    words: int
    words_per_min: float
    speech_ratio: float | None = Field(default=None, description="Share of the audio with speech")
    mean_logprob: float | None = None
    low_confidence_share: float = Field(description="Share of segments the model was unsure of")
    detected_language: str | None = None
    language_probability: float | None = None


class QualityReport(BaseModel):
    flags: list[QualityFlag]
    metrics: QualityMetrics

    @property
    def needs_review(self) -> bool:
        return bool(self.flags)


class TranscriptResult(BaseModel):
    """Full pipeline result: returned by GET /result?format=json."""

    job_id: UUID
    language: str | None
    duration: float = Field(ge=0)
    engine: EngineInfo
    segments: list[Segment]
    chunks: list[Chunk]
    quality: QualityReport | None = None


# ---------- API contract ----------


class JobCreated(BaseModel):
    job_id: UUID
    status: JobStatus


class JobSummary(BaseModel):
    job_id: UUID
    filename: str
    status: JobStatus
    progress: float = Field(ge=0, le=1)
    duration_s: float | None = None
    owner: str | None = Field(default=None, description="Username of the uploader")
    owner_name: str | None = Field(default=None, description="Full name of the uploader")
    needs_review: bool = Field(default=False, description="The transcript has quality flags")
    created_at: datetime


class JobDetail(JobSummary):
    stage: str | None = None
    stage_timings: dict[str, float] = Field(default_factory=dict, description="Seconds per stage")
    size_bytes: int
    language: str | None = None
    attempts: int = 0
    error: str | None = None
    finished_at: datetime | None = None
    quality: QualityReport | None = None


class JobList(BaseModel):
    items: list[JobSummary]


class UserUsage(BaseModel):
    username: str
    full_name: str | None
    role: Literal["user", "admin"]
    jobs: int
    done: int
    failed: int
    audio_s: float
    storage_bytes: int
    last_upload_at: datetime | None


class DailyUsage(BaseModel):
    date: str = Field(description="ISO date (UTC)")
    jobs: int
    audio_min: float


class AdminOverview(BaseModel):
    users: int
    jobs: int
    done: int
    failed: int
    active: int
    audio_s: float = Field(description="Total seconds of audio transcribed successfully")
    storage_bytes: int
    avg_processing_s: float | None = Field(description="Mean time from start to finish")
    daily: list[DailyUsage] = Field(description="Last 14 days, oldest first")
    languages: dict[str, int]
    per_user: list[UserUsage]
    flagged: int = Field(description="Finished jobs whose transcript has quality flags")
    flag_counts: dict[str, int] = Field(description="How often each quality flag was raised")
    retried: int = Field(description="Jobs that needed more than one attempt")
    realtime_factor: float | None = Field(
        description="Seconds of audio transcribed per second of processing, "
        "for the device named in `speed_device`"
    )
    speed_device: str | None = Field(
        description="Device (`cpu` or `cuda`) the latest finished job ran on; "
        "`realtime_factor` only counts jobs on this device"
    )
    p95_processing_s: float | None
    log_errors_24h: int = Field(description="Error-level log lines in the last 24 hours")


class LanguageOption(BaseModel):
    code: str
    name: str


class CapabilitiesOut(BaseModel):
    """What this deployment accepts. Clients should build their pickers from this."""

    engine: str
    model: str
    formats: list[str] = Field(description="Accepted file extensions, with the dot")
    languages: list[LanguageOption]
    auto_detect: bool = Field(description="Whether the language can be left for the model to find")
    max_upload_mb: int
    max_duration_s: int


class LogEntry(BaseModel):
    id: int
    ts: datetime
    level: str
    service: str
    logger: str
    event: str
    request_id: str | None = None
    job_id: str | None = None
    data: dict = Field(default_factory=dict, description="Remaining structured fields")


class LogList(BaseModel):
    items: list[LogEntry]
    next_before_id: int | None = Field(description="Pass as before_id to load older entries")


class MediaLink(BaseModel):
    url: str = Field(description="Path on this API; valid without auth headers until expires_at")
    expires_at: datetime


# ---------- Auth ----------


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    username: str
    full_name: str | None
    role: Literal["user", "admin"]


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"  # noqa: S105 - OAuth2 scheme name
    expires_in: int = Field(description="Seconds until the token expires")
    user: UserOut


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
