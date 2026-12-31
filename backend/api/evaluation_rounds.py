"""Materialize the schedule when it changes, never during the minute check."""

from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from api.models.competition import EvaluationRound

BERLIN = ZoneInfo("Europe/Berlin")


def utc(instant):
    return instant.astimezone(timezone.utc).replace(tzinfo=None)


def schedule(comp):
    days = sorted({
        date.fromisoformat(d.strip()) for d in (comp.evaluation_days or "").split(",") if d.strip()
    })
    if not days:
        count = (comp.end_date - comp.start_date).days + 1
        days = (comp.start_date + timedelta(days=i) for i in range(count))

    clock = time.fromisoformat(comp.evaluation_time)
    start = utc(datetime.combine(comp.start_date, time.min, BERLIN))
    for day in days:
        if comp.start_date <= day <= comp.end_date:
            end = utc(datetime.combine(day, clock, BERLIN))
            yield dict(competition_id=comp.id, date=day, starts_at=start, deadline=end)
            start = end


def save_schedule(db, comp, now):
    """Replace future rounds only. A past deadline is binding even during downtime."""
    db.flush()
    cutoff = utc(now)
    existing = db.query(EvaluationRound).filter_by(competition_id=comp.id)
    frozen = existing.filter(EvaluationRound.deadline <= cutoff).order_by(EvaluationRound.date.desc()).first()
    # A newly added past date never ran. Preserve the open window, including
    # its original lower bound when earlier rounds predate the migration.
    previous = frozen.deadline if frozen else db.query(EvaluationRound.starts_at).filter(
        EvaluationRound.competition_id == comp.id, EvaluationRound.starts_at <= cutoff,
        EvaluationRound.deadline > cutoff,
    ).scalar()
    existing.filter(EvaluationRound.deadline > cutoff).delete(synchronize_session="fetch")
    for row in schedule(comp):
        if frozen and row["date"] <= frozen.date:
            continue
        if row["deadline"] <= cutoff:
            continue
        if previous is not None:
            row["starts_at"] = previous
        db.add(EvaluationRound(**row))
        previous = row["deadline"]
