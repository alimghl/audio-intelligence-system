"""Domain models and the API contract. FastAPI publishes these at /openapi.json.

Field descriptions and examples here end up in the API documentation, so keep them accurate.
"""

from datetime import datetime
from enum import StrEnum
from typing import Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

_JOB_ID = "56e27db9-19fc-4915-9e93-f2426debfa4a"


class JobStatus(StrEnum):
    """Lifecycle of a transcription job: QUEUED -> PROCESSING -> DONE or FAILED."""

    QUEUED = "QUEUED"
    PROCESSING = "PROCESSING"
    DONE = "DONE"
    FAILED = "FAILED"


class _TimeSpan(BaseModel):
    """Base for anything with start/end seconds in the original audio."""

    start: float = Field(ge=0, description="Seconds from the start of the original audio")
    end: float = Field(ge=0, description="Seconds from the start of the original audio")

    @model_validator(mode="after")
    def _end_after_start(self) -> Self:
        if self.end < self.start:
            raise ValueError("end must be >= start")
        return self


# ---------- Domain (pipeline output) ----------


class Segment(_TimeSpan):
    """One transcribed segment with timestamps."""

    id: int = Field(ge=0, description="Position of the segment in the transcript, from 0")
    text: str = Field(description="What was said")
    avg_logprob: float | None = Field(
        default=None, description="Model confidence; closer to 0 is more confident"
    )


class Chunk(_TimeSpan):
    """A RAG chunk: several segments merged, ready to embed and cite."""

    chunk_id: str
    text: str
    segment_ids: list[int] = Field(description="Ids of the segments merged into this chunk")


class EngineInfo(BaseModel):
    """The speech model that produced a transcript."""

    name: str = Field(description="Engine, e.g. faster_whisper")
    model: str = Field(description="Model name, e.g. small")
    device: str = Field(description="cpu or cuda, or api for an OpenAI-compatible API")
    compute_type: str = Field(
        description="Numeric precision, e.g. int8 or float16; for an API, its host name"
    )


class QualityFlag(BaseModel):
    """Something about a transcript that a person should look at."""

    code: str = Field(description="Stable identifier, e.g. too_few_words")
    severity: Literal["warning", "error"]
    message: str = Field(description="Readable explanation, safe to show to users")


class QualityMetrics(BaseModel):
    """Numbers the quality flags are derived from."""

    words: int = Field(description="Words in the transcript")
    words_per_min: float = Field(description="Speaking rate over the whole recording")
    speech_ratio: float | None = Field(default=None, description="Share of the audio with speech")
    mean_logprob: float | None = Field(default=None, description="Mean segment confidence")
    low_confidence_share: float = Field(description="Share of segments the model was unsure of")
    detected_language: str | None = Field(default=None, description="Language the model heard")
    language_probability: float | None = Field(
        default=None, description="Model confidence in detected_language, 0 to 1"
    )


class QualityReport(BaseModel):
    """Automatic checks on a finished transcript. Any flag means it needs review."""

    flags: list[QualityFlag]
    metrics: QualityMetrics

    @property
    def needs_review(self) -> bool:
        return bool(self.flags)


class TranscriptResult(BaseModel):
    """Full pipeline result: returned by GET /result?format=json."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "job_id": _JOB_ID,
                    "language": "en",
                    "duration": 182.4,
                    "engine": {
                        "name": "faster_whisper",
                        "model": "small",
                        "device": "cuda",
                        "compute_type": "float16",
                    },
                    "segments": [
                        {
                            "id": 0,
                            "start": 0.0,
                            "end": 4.2,
                            "text": "Thanks for calling, how can I help?",
                            "avg_logprob": -0.21,
                        }
                    ],
                    "chunks": [],
                    "quality": None,
                }
            ]
        }
    )

    job_id: UUID
    language: str | None = Field(description="ISO 639-1 code of the transcript language")
    duration: float = Field(ge=0, description="Length of the audio in seconds")
    engine: EngineInfo
    segments: list[Segment]
    chunks: list[Chunk] = Field(description="Reserved for search; currently always empty")
    quality: QualityReport | None = None


# ---------- API contract ----------


class JobCreated(BaseModel):
    """The upload was accepted and queued."""

    model_config = ConfigDict(
        json_schema_extra={"examples": [{"job_id": _JOB_ID, "status": "QUEUED"}]}
    )

    job_id: UUID = Field(description="Use it to poll GET /v1/transcriptions/{job_id}")
    status: JobStatus


class JobSummary(BaseModel):
    """One job in a list."""

    job_id: UUID
    filename: str = Field(description="Original file name of the upload")
    status: JobStatus
    progress: float = Field(ge=0, le=1, description="0 to 1")
    duration_s: float | None = Field(default=None, description="Audio length in seconds")
    owner: str | None = Field(default=None, description="Username of the uploader")
    owner_name: str | None = Field(default=None, description="Full name of the uploader")
    needs_review: bool = Field(default=False, description="The transcript has quality flags")
    created_at: datetime


class JobDetail(JobSummary):
    """Everything known about one job, including timings and errors."""

    stage: str | None = Field(
        default=None,
        description="Pipeline stage now running or last run: normalize, split, load_model, "
        "transcribe, postprocess or save. Long audio reports the piece being transcribed, "
        "e.g. transcribe:3/12",
    )
    stage_timings: dict[str, float] = Field(default_factory=dict, description="Seconds per stage")
    size_bytes: int = Field(description="Size of the uploaded file")
    language: str | None = Field(default=None, description="Transcript language once known")
    attempts: int = Field(default=0, description="How many times the worker ran this job")
    error: str | None = Field(default=None, description="Why the job failed, if it did")
    finished_at: datetime | None = None
    quality: QualityReport | None = None


class JobList(BaseModel):
    items: list[JobSummary] = Field(description="Newest first")


class UserUsage(BaseModel):
    """Usage totals for one account."""

    username: str
    full_name: str | None
    role: Literal["user", "admin"]
    jobs: int = Field(description="All uploads")
    done: int = Field(description="Uploads transcribed successfully")
    failed: int
    audio_s: float = Field(description="Seconds of audio transcribed successfully")
    storage_bytes: int = Field(description="Disk used by this user's uploads")
    last_upload_at: datetime | None


class DailyUsage(BaseModel):
    date: str = Field(description="ISO date (UTC)")
    jobs: int
    audio_min: float = Field(description="Minutes of audio uploaded that day")


class AdminOverview(BaseModel):
    """Usage, performance and quality across all users."""

    users: int
    jobs: int
    done: int
    failed: int
    active: int = Field(description="Jobs queued or processing right now")
    audio_s: float = Field(description="Total seconds of audio transcribed successfully")
    storage_bytes: int
    avg_processing_s: float | None = Field(description="Mean time from start to finish")
    daily: list[DailyUsage] = Field(description="Last 14 days, oldest first")
    languages: dict[str, int] = Field(description="Most common languages and their job counts")
    per_user: list[UserUsage] = Field(description="Busiest users first")
    flagged: int = Field(description="Finished jobs whose transcript has quality flags")
    flag_counts: dict[str, int] = Field(description="How often each quality flag was raised")
    retried: int = Field(description="Jobs that needed more than one attempt")
    realtime_factor: float | None = Field(
        description="Seconds of audio transcribed per second of processing, "
        "for the device named in `speed_device`"
    )
    speed_device: str | None = Field(
        description="Device (`cpu`, `cuda` or `api`) the latest finished job ran on; "
        "`realtime_factor` only counts jobs on this device"
    )
    p95_processing_s: float | None = Field(description="95th percentile processing time")
    log_errors_24h: int = Field(description="Error-level log lines in the last 24 hours")


class LanguageOption(BaseModel):
    code: str = Field(description="ISO 639-1 code to send as `language`")
    name: str = Field(description="English name, for display")


class CapabilitiesOut(BaseModel):
    """What this deployment accepts. Clients should build their pickers from this."""

    engine: str
    model: str
    formats: list[str] = Field(description="Accepted file extensions, with the dot")
    languages: list[LanguageOption]
    auto_detect: bool = Field(description="Whether the language can be left for the model to find")
    max_upload_mb: int = Field(description="Largest accepted upload, in MB")
    max_duration_s: int = Field(description="Longest accepted recording, in seconds")


class LogEntry(BaseModel):
    """One structured log line from the API or the worker."""

    id: int
    ts: datetime
    level: str = Field(description="debug, info, warning, error or critical")
    service: str = Field(description="api or worker")
    logger: str = Field(description="Python module that wrote the line")
    event: str = Field(description="Event name, e.g. job_created")
    request_id: str | None = None
    job_id: str | None = None
    data: dict = Field(default_factory=dict, description="Remaining structured fields")


class LogList(BaseModel):
    items: list[LogEntry] = Field(description="Newest first")
    next_before_id: int | None = Field(description="Pass as before_id to load older entries")


class MediaLink(BaseModel):
    """A time-limited URL that works without auth headers."""

    url: str = Field(description="Path on this API; valid without auth headers until expires_at")
    expires_at: datetime


class HealthOut(BaseModel):
    status: Literal["ok"]


class WhoAmI(BaseModel):
    """The caller as resolved from the credentials."""

    subject: str = Field(description="Username, or service-client for the API key")
    role: Literal["service", "user", "admin"]


# ---------- Auth ----------


class LoginRequest(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={"examples": [{"username": "demo", "password": "change-me-demo"}]}
    )

    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


class UserOut(BaseModel):
    """A user account. Passwords are never returned."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    username: str
    full_name: str | None
    role: Literal["user", "admin"]


class TokenResponse(BaseModel):
    """Send access_token as `Authorization: Bearer <access_token>`."""

    access_token: str = Field(description="Signed JWT")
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
    code: str = Field(description="Stable machine-readable code, e.g. not_found")
    message: str = Field(description="Readable explanation, safe to show to users")


class ErrorResponse(BaseModel):
    """The body of every error response."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [{"error": {"code": "not_found", "message": "Transcription not found"}}]
        }
    )

    error: ErrorBody
