import unittest
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import Session

from api.config import settings
from api.models import Base, Competition
from api.models.database import migrate_legacy_schema
from api.routes.admin import create_competition, update_competition
from api.routes.competitions import get_active_competition
from api.schemas.competition import CompetitionCreate, CompetitionOut, CompetitionUpdate


class SubmissionFormatTest(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine)
        self.db = self.enterContext(Session(engine))

    def create(self, **fields):
        return create_competition(CompetitionCreate(
            name="Example",
            start_date=date.today(),
            end_date=date.today() + timedelta(days=1),
            required_predictions=[{"field": "prediction", "type": "boolean"}],
            **fields,
        ), db=self.db).id

    def active(self):
        self.db.expire_all()
        return CompetitionOut.model_validate(get_active_competition(self.db))

    def test_create_edit_and_remove_example(self):
        instructions = "Use a header row"
        example = "id,prediction\n1,0\n2,1\n"
        challenge_id = self.create(submission_format=instructions, submission_example=example)
        self.assertEqual(self.active().submission_example, example)

        def update(**fields):
            update_competition(challenge_id, CompetitionUpdate(**fields), db=self.db)
            return self.active()

        self.assertEqual(update(name="Renamed").submission_example, example)
        self.assertEqual(update(submission_format="").submission_example, example)
        self.assertEqual(update(submission_format=instructions).submission_format, instructions)
        for value in ("id,prediction\n3,1", "", "another example", "  \n "):
            active = update(submission_example=value)
            self.assertEqual(active.submission_example, value if value.strip() else "")
            self.assertEqual(active.submission_format, instructions)

    def test_legacy_client_omits_example(self):
        self.create(submission_format="Use original IDs")
        self.assertEqual(self.active().submission_example, "")
        self.assertEqual(self.active().submission_format, "Use original IDs")

    def test_blank_example_is_not_saved(self):
        self.create(submission_example="  \n\t")
        self.assertEqual(self.active().submission_example, "")


class SubmissionMigrationTest(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        url = f"sqlite:///{(folder / 'test.db').as_posix()}"
        self.enterContext(patch.object(settings, "DATABASE_URL", url))
        self.config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
        self.engine = create_engine(url)
        self.addCleanup(self.engine.dispose)

    def test_upgrade_preserves_existing_instructions(self):
        command.upgrade(self.config, "749fa66ca8b1")
        with self.engine.begin() as conn:
            conn.execute(text(
                "INSERT INTO competitions (name, start_date, end_date, required_predictions, submission_format) "
                "VALUES ('Existing', '2020-01-01', '2020-01-02', '[]', 'Keep IDs')"
            ))
        command.upgrade(self.config, "head")
        with self.engine.connect() as conn:
            row = conn.execute(text("SELECT submission_format, submission_example FROM competitions")).one()
            self.assertEqual(tuple(row), ("Keep IDs", ""))
        command.downgrade(self.config, "749fa66ca8b1")
        columns = inspect(self.engine).get_columns("competitions")
        self.assertNotIn("submission_example", {column["name"] for column in columns})
        with self.engine.connect() as conn:
            self.assertEqual(conn.scalar(text("SELECT submission_format FROM competitions")), "Keep IDs")

    def test_seed_on_baseline_schema(self):
        self.check_seed_on_existing_schema("30b4922ebf85")

    def test_seed_on_format_only_schema(self):
        self.check_seed_on_existing_schema("749fa66ca8b1")

    def check_seed_on_existing_schema(self, revision):
        command.upgrade(self.config, revision)
        # Docker runs seed.py before the API applies pending Alembic revisions.
        migrate_legacy_schema(self.engine)
        Base.metadata.create_all(self.engine)
        with Session(self.engine) as db:
            db.add(Competition(
                name="Seed", start_date=date.today(), end_date=date.today(),
                required_predictions=[{"field": "price", "type": "range"}],
            ))
            db.commit()
        command.upgrade(self.config, "head")
        with Session(self.engine) as db:
            comp = db.query(Competition).one()
            self.assertEqual((comp.submission_format, comp.submission_example), ("", ""))

    def test_seed_before_migrations(self):
        Base.metadata.create_all(self.engine)
        command.upgrade(self.config, "head")
        command.upgrade(self.config, "head")
