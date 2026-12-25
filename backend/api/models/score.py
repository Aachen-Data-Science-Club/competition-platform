from sqlalchemy import Column, Integer, Date, ForeignKey, Index, JSON

from api.models.database import Base


class DailyScore(Base):
    __tablename__ = "daily_scores"
    __table_args__ = (Index("uq_team_round", "competition_id", "date", "team_id", unique=True),)

    id = Column(Integer, primary_key=True, index=True)
    team_id = Column(Integer, ForeignKey("teams.id", ondelete="CASCADE"), nullable=False)
    competition_id = Column(Integer, ForeignKey("competitions.id", ondelete="CASCADE"), nullable=False)
    date = Column(Date, nullable=False)
    points = Column(Integer, default=0)
    details = Column(JSON, default=dict)
