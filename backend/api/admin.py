"""Admin-only reporting: who uses the system, how much, and how it is performing."""

from collections import Counter
from datetime import UTC, date, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import func, or_, select

from backend.api.openapi import errors
from backend.db.models import Job, LogEvent, User
from backend.db.session import DbSession
from backend.logsink import LEVELS
from backend.schemas import AdminOverview, DailyUsage, JobStatus, LogEntry, LogList, UserUsage
from backend.security import CurrentPrincipal

router = APIRouter(prefix="/v1/admin", tags=["admin"])

_DAYS = 14
_ACTIVE = (JobStatus.QUEUED, JobStatus.PROCESSING)


def _utc(moment: datetime) -> datetime:
    """SQLite returns naive datetimes; treat them as UTC like Postgres does."""
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def _require_admin(principal: CurrentPrincipal) -> None:
    if not principal.sees_all_jobs:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Administrator access required")


def _percentile(values: list[float], share: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(share * len(ordered)))]


def _speed(done_jobs: list[Job]) -> tuple[float | None, str | None]:
    """Audio seconds per processing second, for the device the latest job ran on.

    CPU and GPU runs differ a lot, so they are never averaged together: the figure always
    describes one device, and the device is returned so the dashboard can say which.
    """
    timed = [job for job in done_jobs if job.started_at and job.finished_at and job.engine]
    if not timed:
        return None, None
    latest = max(timed, key=lambda job: _utc(job.finished_at))
    device = latest.engine.get("device")
    same = [job for job in timed if job.engine.get("device") == device]
    processing = sum((_utc(job.finished_at) - _utc(job.started_at)).total_seconds() for job in same)
    audio = sum(job.duration_s or 0 for job in same)
    return (round(audio / processing, 1) if processing else None), device


@router.get("/overview", summary="Usage and performance overview", responses=errors(401, 403))
def overview(principal: CurrentPrincipal, session: DbSession) -> AdminOverview:
    """Usage, performance and quality metrics across all users.

    Includes totals, a 14-day trend, per-user usage, quality flag counts, processing speed
    and the number of error log lines in the last 24 hours.

    Roles: `admin`, `service`.
    """
    _require_admin(principal)

    users = list(session.scalars(select(User).order_by(User.username)))
    jobs = list(session.scalars(select(Job)))

    first_day = datetime.now(UTC).date() - timedelta(days=_DAYS - 1)
    trend: dict[date, list[float]] = {first_day + timedelta(days=i): [0, 0.0] for i in range(_DAYS)}
    durations: list[float] = []
    for job in jobs:
        day = _utc(job.created_at).date()
        if day in trend:
            trend[day][0] += 1
            trend[day][1] += (job.duration_s or 0) / 60
        if job.status == JobStatus.DONE and job.started_at and job.finished_at:
            durations.append((_utc(job.finished_at) - _utc(job.started_at)).total_seconds())

    per_user = []
    for user in users:
        own = [job for job in jobs if job.owner_id == user.id]
        per_user.append(
            UserUsage(
                username=user.username,
                full_name=user.full_name,
                role=user.role,
                jobs=len(own),
                done=sum(job.status == JobStatus.DONE for job in own),
                failed=sum(job.status == JobStatus.FAILED for job in own),
                audio_s=sum(job.duration_s or 0 for job in own if job.status == JobStatus.DONE),
                storage_bytes=sum(job.size_bytes for job in own),
                last_upload_at=max((job.created_at for job in own), default=None),
            )
        )

    done_jobs = [job for job in jobs if job.status == JobStatus.DONE]
    flag_counts = Counter(
        flag["code"] for job in done_jobs for flag in (job.quality or {}).get("flags", [])
    )
    realtime_factor, speed_device = _speed(done_jobs)
    day_ago = datetime.now(UTC) - timedelta(days=1)
    log_errors = session.scalar(
        select(func.count())
        .select_from(LogEvent)
        .where(LogEvent.level.in_(("error", "critical")), LogEvent.ts >= day_ago)
    )

    return AdminOverview(
        users=len(users),
        jobs=len(jobs),
        done=sum(job.status == JobStatus.DONE for job in jobs),
        failed=sum(job.status == JobStatus.FAILED for job in jobs),
        active=sum(job.status in _ACTIVE for job in jobs),
        audio_s=sum(job.duration_s or 0 for job in jobs if job.status == JobStatus.DONE),
        storage_bytes=sum(job.size_bytes for job in jobs),
        avg_processing_s=sum(durations) / len(durations) if durations else None,
        daily=[
            DailyUsage(date=day.isoformat(), jobs=int(count), audio_min=round(minutes, 1))
            for day, (count, minutes) in trend.items()
        ],
        languages=dict(Counter(job.language for job in jobs if job.language).most_common(6)),
        per_user=sorted(per_user, key=lambda row: row.jobs, reverse=True),
        flagged=sum(bool(job.quality and job.quality.get("flags")) for job in done_jobs),
        flag_counts=dict(flag_counts.most_common()),
        retried=sum(job.attempts > 1 for job in jobs),
        realtime_factor=realtime_factor,
        speed_device=speed_device,
        p95_processing_s=_percentile(durations, 0.95),
        log_errors_24h=log_errors or 0,
    )


@router.get("/logs", summary="Search application logs", responses=errors(401, 403, 422))
def logs(
    principal: CurrentPrincipal,
    session: DbSession,
    level: Annotated[
        str, Query(description="Minimum level: debug, info, warning, error or critical")
    ] = "info",
    service: Annotated[
        str | None, Query(pattern="^(api|worker)$", description="Only lines from this service")
    ] = None,
    job_id: Annotated[
        str | None, Query(max_length=36, description="Only lines about this job")
    ] = None,
    q: Annotated[
        str | None,
        Query(max_length=100, description="Text in the event name, or an exact request id"),
    ] = None,
    limit: Annotated[int, Query(ge=1, le=500, description="Lines per page")] = 100,
    before_id: Annotated[int | None, Query(description="Only entries older than this id")] = None,
) -> LogList:
    """Recent application log lines from the API and the worker, newest first.

    Page through older lines by passing `next_before_id` from the response as `before_id`.
    Only available when the database log sink is on (`LOG_TO_DB=true`).

    Roles: `admin`, `service`.
    """
    _require_admin(principal)
    level = level.lower()
    if level not in LEVELS:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"level must be one of {LEVELS}")

    query = select(LogEvent).where(LogEvent.level.in_(LEVELS[LEVELS.index(level) :]))
    if service:
        query = query.where(LogEvent.service == service)
    if job_id:
        query = query.where(LogEvent.job_id == job_id)
    if q:
        query = query.where(or_(LogEvent.event.ilike(f"%{q}%"), LogEvent.request_id == q))
    if before_id:
        query = query.where(LogEvent.id < before_id)
    rows = list(session.scalars(query.order_by(LogEvent.id.desc()).limit(limit + 1)))

    more = len(rows) > limit
    rows = rows[:limit]
    return LogList(
        items=[
            LogEntry(
                id=row.id,
                ts=_utc(row.ts),
                level=row.level,
                service=row.service,
                logger=row.logger,
                event=row.event,
                request_id=row.request_id,
                job_id=row.job_id,
                data=row.data or {},
            )
            for row in rows
        ],
        next_before_id=rows[-1].id if more else None,
    )
