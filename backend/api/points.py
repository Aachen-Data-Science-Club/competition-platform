from sqlalchemy import func
from sqlalchemy.orm import Session

from api.models.score import DailyScore


# Team.total_points is a cached value that is only refreshed by the evaluator
# and can get out of sync, so all views sum the daily scores directly
# (same logic as /api/leaderboard/global).

def team_points(db: Session, team_id: int) -> int:
    total = (
        db.query(func.coalesce(func.sum(DailyScore.points), 0))
        .filter(DailyScore.team_id == team_id)
        .scalar()
    )
    return int(total)


def all_team_points(db: Session) -> dict[int, int]:
    rows = (
        db.query(DailyScore.team_id, func.sum(DailyScore.points))
        .group_by(DailyScore.team_id)
        .all()
    )
    return {team_id: int(points or 0) for team_id, points in rows}
