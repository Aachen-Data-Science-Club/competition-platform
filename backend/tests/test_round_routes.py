import unittest
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from api.evaluation_rounds import BERLIN
from api.models import Base
from api.models.competition import EvaluationRound
from api.routes.admin import create_competition, delete_competition, update_competition
from api.routes.competitions import download_next_test_data
from api.schemas.competition import CompetitionCreate, CompetitionUpdate


class RoundRouteTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine)
        self.db = self.enterContext(Session(engine, autoflush=False))
        self.first = datetime.now(BERLIN).date() + timedelta(days=2)
        self.last = self.first + timedelta(days=2)
        self.body = CompetitionCreate(
            name="Cars", start_date=self.first, end_date=self.last,
            required_predictions=[{"field": "brand", "type": "boolean"}],
        )

    def test_schedule_follows_admin_edits_and_test_data_download(self):
        comp = create_competition(self.body, admin={}, db=self.db)
        self.assertEqual(self.db.query(EvaluationRound).count(), 3)
        body = CompetitionUpdate(evaluation_days=self.last.isoformat())
        update_competition(comp.id, body, admin={}, db=self.db)
        self.assertEqual(self.db.query(EvaluationRound).one().date, self.last)
        folder = Path(self.enterContext(TemporaryDirectory()))
        path = folder / "test.zip"
        path.touch()
        comp.evaluation_datasets = {self.last.isoformat(): {"unlabeled": str(path)}}
        self.db.commit()
        response = download_next_test_data(comp.id, current_user={}, db=self.db)
        self.assertEqual(response.path, str(path))
        delete_competition(comp.id, admin={}, db=self.db)
        self.assertEqual(self.db.query(EvaluationRound).count(), 0)

    def test_invalid_schedule_is_rejected(self):
        self.body.evaluation_days = "invalid date"
        with self.assertRaises(HTTPException) as error:
            create_competition(self.body, admin={}, db=self.db)
        self.assertEqual(error.exception.status_code, 422)
        self.db.rollback()
        self.assertEqual(self.db.query(EvaluationRound).count(), 0)
