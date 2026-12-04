"""Admin-only reporting: who uses the system, how much, and how it is performing."""

from collections import Counter
from datetime import UTC, date, datetime, timedelta

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

from backend.db.models import Job, User
from backend.db.session import DbSession
from backend.schemas import AdminOverview, DailyUsage, JobStatus, UserUsage
from backend.security import CurrentPrincipal

router = APIRouter(prefix="/v1/admin", tags=["admin"])

_DAYS = 14
_ACTIVE = (JobStatus.QUEUED, JobStatus.PROCESSING)


def _utc(moment: datetime) -> datetime:
    """SQLite returns naive datetimes; treat them as UTC like Postgres does."""
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


@router.get("/overview")
def overview(principal: CurrentPrincipal, session: DbSession) -> AdminOverview:
    """Usage totals, a 14-day trend and a per-user breakdown. Admins and service clients only."""
    if not principal.sees_all_jobs:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Administrator access required")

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
    )
