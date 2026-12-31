import unittest
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from alembic import command
from alembic.config import Config
from sqlalchemy import MetaData, Table, create_engine, inspect
from sqlalchemy.orm import Session

from api.config import settings
from api.evaluation_rounds import BERLIN
from api.models import Base
from api.models.competition import EvaluationRound


class RoundMigrationTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        url = f"sqlite:///{(root / 'isolated.db').as_posix()}"
        self.enterContext(patch.object(settings, "DATABASE_URL", url))
        self.engine = create_engine(url)
        self.addCleanup(self.engine.dispose)
        self.config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))

    def test_existing_database_keeps_old_rounds_out_of_the_queue(self):
        command.upgrade(self.config, "30b4922ebf85")
        today = datetime.now(BERLIN).date()
        yesterday = today - timedelta(days=1)
        tomorrow = today + timedelta(days=1)
        # Insert using the historical schema, before newer competition fields exist.
        competitions = Table("competitions", MetaData(), autoload_with=self.engine)
        with self.engine.begin() as conn:
            conn.execute(competitions.insert().values(
                name="existing", start_date=yesterday, end_date=tomorrow,
                evaluation_time="20:00", evaluation_days=f"{yesterday},{today},{tomorrow}",
                required_predictions=[],
            ))
        command.upgrade(self.config, "head")
        with Session(self.engine) as db:
            rounds = db.query(EvaluationRound).order_by(EvaluationRound.date).all()
            self.assertEqual([r.date for r in rounds], [today, tomorrow])
            self.assertEqual(rounds[0].deadline, rounds[1].starts_at)
        indexes = inspect(self.engine).get_indexes("daily_scores")
        self.assertTrue(any(i["name"] == "uq_team_round" and i["unique"] for i in indexes))
        command.downgrade(self.config, "30b4922ebf85")
        self.assertFalse(inspect(self.engine).has_table("evaluation_rounds"))

    def test_invalid_legacy_date_does_not_block_other_competitions(self):
        command.upgrade(self.config, "30b4922ebf85")
        tomorrow = datetime.now(BERLIN).date() + timedelta(days=1)
        competitions = Table("competitions", MetaData(), autoload_with=self.engine)
        with self.engine.begin() as conn:
            for name, days in [("invalid", "not a date"), ("valid", tomorrow.isoformat())]:
                conn.execute(competitions.insert().values(
                    name=name, start_date=tomorrow, end_date=tomorrow, evaluation_time="20:00",
                    evaluation_days=days, required_predictions=[],
                ))
        with self.assertWarnsRegex(UserWarning, "competition 1"):
            command.upgrade(self.config, "head")
        with Session(self.engine) as db:
            self.assertEqual(db.query(EvaluationRound).one().competition_id, 2)

    def test_create_all_before_alembic_like_docker_entrypoint(self):
        Base.metadata.create_all(self.engine)
        command.upgrade(self.config, "head")
        command.upgrade(self.config, "head")
        self.assertTrue(inspect(self.engine).has_table("evaluation_rounds"))
