from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from sqlalchemy import func

from api.dependencies import get_db
from api.auth import get_current_user
from api.models.team import Team
from api.models.score import DailyScore
from api.schemas.leaderboard import LeaderboardEntry, CompetitionLeaderboardEntry

router = APIRouter(prefix="/api/leaderboard", tags=["leaderboard"])


@router.get("/global", response_model=list[LeaderboardEntry])
def get_global_leaderboard(
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    # sum the daily scores directly instead of relying on Team.total_points,
    # which is only updated by the evaluator and can get out of sync
    total = func.coalesce(func.sum(DailyScore.points), 0).label("total")
    rows = (
        db.query(Team, total)
        .outerjoin(DailyScore, DailyScore.team_id == Team.id)
        .group_by(Team.id)
        .order_by(total.desc(), Team.name)
        .all()
    )
    result = []
    for i, (team, points) in enumerate(rows):
        result.append(LeaderboardEntry(
            rank=i + 1,
            team_id=team.id,
            team_name=team.name,
            total_points=int(points),
            is_current_team=(team.id == current_user.get("team_id")),
        ))
    return result


@router.get("/competition/{competition_id}", response_model=list[CompetitionLeaderboardEntry])
def get_competition_leaderboard(
    competition_id: int,
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    scores = (
        db.query(
            DailyScore.team_id,
            func.sum(DailyScore.points).label("total"),
        )
        .filter(DailyScore.competition_id == competition_id)
        .group_by(DailyScore.team_id)
        .order_by(func.sum(DailyScore.points).desc())
        .all()
    )

    result = []
    for i, row in enumerate(scores):
        team = db.query(Team).filter(Team.id == row.team_id).first()
        if team:
            result.append(CompetitionLeaderboardEntry(
                rank=i + 1,
                team_id=team.id,
                team_name=team.name,
                competition_points=row.total,
                is_current_team=(team.id == current_user.get("team_id")),
            ))
    return result
