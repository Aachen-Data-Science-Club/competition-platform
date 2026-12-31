"""Persist evaluation deadlines and prevent duplicate team scores."""

import warnings
from datetime import datetime

import sqlalchemy as sa
from alembic import op

from api.evaluation_rounds import BERLIN, schedule

revision = "a87d61f38401"
down_revision = "30b4922ebf85"
branch_labels = None
depends_on = None


def upgrade():
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    if "uq_team_round" not in {i["name"] for i in inspector.get_indexes("daily_scores")}:
        duplicate = conn.execute(sa.text(
            "SELECT competition_id, date, team_id FROM daily_scores "
            "GROUP BY competition_id, date, team_id HAVING COUNT(*) > 1 LIMIT 1"
        )).first()
        if duplicate:
            raise RuntimeError(f"Resolve duplicate daily scores before migrating: {duplicate}")
        op.create_index("uq_team_round", "daily_scores", ["competition_id", "date", "team_id"], unique=True)

    # seed.py can already have created tables via Base.metadata.create_all.
    if not inspector.has_table("evaluation_rounds"):
        op.create_table(
            "evaluation_rounds",
            sa.Column("competition_id", sa.Integer, sa.ForeignKey("competitions.id", ondelete="CASCADE"), primary_key=True),
            sa.Column("date", sa.Date, primary_key=True),
            sa.Column("starts_at", sa.DateTime, nullable=False),
            sa.Column("deadline", sa.DateTime, nullable=False),
            sa.Column("completed_at", sa.DateTime),
        )
        op.create_index("ix_rounds_due", "evaluation_rounds", ["completed_at", "deadline"])

    # Do not silently rescore historical competitions on first deployment.
    today = datetime.now(BERLIN).date()
    meta = sa.MetaData()
    competitions = sa.Table("competitions", meta, autoload_with=conn)
    rounds = sa.Table("evaluation_rounds", meta, autoload_with=conn)
    existing = set(conn.execute(sa.select(rounds.c.competition_id, rounds.c.date)))
    for comp in conn.execute(sa.select(competitions).where(competitions.c.end_date >= today)):
        try:
            rows = [r for r in schedule(comp) if r["date"] >= today and (comp.id, r["date"]) not in existing]
        except (ValueError, TypeError) as exc:
            # Older versions accepted free-text dates. Do not invent deadlines.
            warnings.warn(
                f"Invalid schedule for competition {comp.id}. Correct and save it in the admin panel "
                f"to enable evaluation: {exc}"
            )
            continue
        if rows:
            conn.execute(rounds.insert(), rows)


def downgrade():
    op.drop_table("evaluation_rounds")
    op.drop_index("uq_team_round", table_name="daily_scores")
