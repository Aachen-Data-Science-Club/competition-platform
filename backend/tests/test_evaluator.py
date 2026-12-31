"""From backend/ run: python -m unittest discover -s tests -v"""

import unittest
from contextlib import redirect_stdout
from datetime import date, datetime
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from api.models import Base, Competition, DailyScore, Team
from api.models.competition import EvaluationRound
from api.evaluation_rounds import BERLIN, save_schedule
from ml import evaluator


class EvaluatorTests(unittest.TestCase):
    def setUp(self):
        self.files = Path(self.enterContext(TemporaryDirectory()))
        self.engine = create_engine("sqlite://")
        self.addCleanup(self.engine.dispose)
        Base.metadata.create_all(self.engine)
        self.db = self.enterContext(Session(self.engine, autoflush=False))
        self.log = self.enterContext(redirect_stdout(StringIO()))
        self.comp = Competition(
            name="Cars", start_date=date(2026, 12, 19), end_date=date(2026, 12, 22),
            evaluation_days="2026-12-20, 2026-12-22", evaluation_time="20:00",
            required_predictions=[{"field": "brand", "type": "boolean"}],
        )
        self.team = Team(name="A", created_at=datetime(2026, 12, 1))
        self.db.add_all([self.comp, self.team])
        save_schedule(self.db, self.comp, datetime(2026, 12, 18, tzinfo=BERLIN))
        self.db.commit()
        self.labels("2026-12-20", "BMW")

    def labels(self, day, brand):
        path = self.files / f"{day}.zip"
        with ZipFile(path, "w") as archive:
            archive.writestr("labels.csv", f"brand\n{brand}\n")
        self.comp.evaluation_datasets = {
            **self.comp.evaluation_datasets, day: {"labeled": str(path)}
        }
        self.db.commit()

    def upload(self, utc, csv, team=None):
        path = self.files / f"predictions-{len(list(self.files.iterdir()))}.csv"
        path.write_text(csv, encoding="utf-8")
        # Match the exact representation of SQLite's CURRENT_TIMESTAMP.
        self.db.execute(text(
            "INSERT INTO submissions (team_id, competition_id, file_path, submitted_at) "
            "VALUES (:team, :comp, :path, :utc)"
        ), dict(team=(team or self.team).id, comp=self.comp.id, path=str(path), utc=utc))
        self.db.commit()
        return path

    def tick(self, berlin_time):
        now = datetime.fromisoformat(berlin_time).replace(tzinfo=evaluator.BERLIN)
        return evaluator.evaluate_due_rounds(self.db, now)

    def test_waits_until_deadline_and_runs_on_the_minute(self):
        self.upload("2026-12-20 18:59:59", "brand\nBMW\n")
        self.tick("2026-12-20 19:59:59")
        self.assertEqual(self.db.query(DailyScore).count(), 0)
        self.tick("2026-12-20 20:00:30")
        self.assertEqual(self.db.query(DailyScore).one().points, 100)
        self.assertNotIn("Catching up", self.log.getvalue())

    def test_catch_up_uses_original_deadline_and_survives_restart(self):
        self.upload("2026-12-19 10:00:00", "brand\nBMW\n")
        self.upload("2026-12-20 19:00:00", "brand\nAudi\n")
        self.tick("2026-12-20 20:05")
        self.assertIn("Catching up", self.log.getvalue())
        self.assertIn("20:05", self.log.getvalue())
        self.db.close()
        self.db = self.enterContext(Session(self.engine, autoflush=False))
        self.comp = self.db.query(Competition).one()
        with patch.object(evaluator, "_read_csv_from_zip") as read:
            self.tick("2026-12-20 20:06")
            read.assert_not_called()
        score = self.db.query(DailyScore).one()
        self.assertEqual((score.date, score.points), (date(2026, 12, 20), 100))

    def test_manual_trigger_respects_the_deadline_and_does_not_rescore(self):
        self.upload("2026-12-19 10:00:00", "brand\nBMW\n")
        with patch.object(evaluator, "datetime") as clock:
            clock.now.return_value = datetime(2026, 12, 20, 19, 59, tzinfo=BERLIN)
            self.assertEqual(evaluator.run_single_evaluation(self.db, self.comp), 0)
            clock.now.return_value = datetime(2026, 12, 20, 20, 5, tzinfo=BERLIN)
            self.assertEqual(evaluator.run_single_evaluation(self.db, self.comp), 1)
            self.assertEqual(evaluator.run_single_evaluation(self.db, self.comp), 0)
        self.assertEqual(self.db.query(DailyScore).one().points, 100)

    def test_unscheduled_day(self):
        with patch.object(evaluator, "_evaluate_round") as run:
            self.tick("2026-12-19 22:00")
            run.assert_not_called()
        self.assertEqual(self.db.query(DailyScore).count(), 0)

    def test_different_competition_and_day_do_not_block_evaluation(self):
        other = Competition(
            name="Other", start_date=date(2026, 12, 1), end_date=date(2026, 12, 20),
            required_predictions=[],
        )
        self.db.add(other)
        self.db.flush()
        for comp, day in [(other, 20), (self.comp, 19)]:
            self.db.add(DailyScore(
                team_id=self.team.id, competition_id=comp.id, date=date(2026, 12, day), points=5
            ))
        self.upload("2026-12-20 18:59:59", "brand\nBMW\n")
        self.tick("2026-12-20 20:05")
        self.assertEqual(self.db.query(DailyScore).count(), 3)
        self.assertEqual(self.team.total_points, 110)

    def test_retry_after_labels_arrive(self):
        (self.files / "2026-12-20.zip").unlink()
        self.upload("2026-12-20 18:10:00", "brand\nBMW\n")
        self.tick("2026-12-20 20:00")
        self.assertEqual(self.db.query(DailyScore).count(), 0)
        self.labels("2026-12-20", "BMW")
        self.tick("2026-12-20 20:01")
        self.assertEqual(self.db.query(DailyScore).one().points, 100)

    def test_multiple_missed_rounds_after_competition_ended(self):
        self.labels("2026-12-22", "Audi")
        self.upload("2026-12-19 10:00:00", "brand\nBMW\n")
        self.upload("2026-12-20 19:00:00", "brand\nAudi\n")
        self.upload("2026-12-22 19:00:00", "brand\nBMW\n")
        self.assertEqual(self.tick("2026-12-25 01:00"), 2)
        self.assertEqual(self.tick("2026-12-25 01:01"), 0)
        scores = self.db.query(DailyScore).order_by(DailyScore.date).all()
        self.assertEqual([(s.date.day, s.points) for s in scores], [(20, 100), (22, 100)])
        self.assertEqual(self.team.total_points, 200)

    def test_last_valid_upload_and_no_carry_over(self):
        self.labels("2026-12-22", "BMW")
        self.upload("2026-12-19 09:00:00", "brand\nAudi\n")
        self.upload("2026-12-19 12:00:00", "brand\nBMW\n")
        self.upload("2026-12-20 15:00:00", "wrong\nAudi\n")
        self.upload("2026-12-20 16:00:00", "")
        self.tick("2026-12-22 20:00")
        first, second = self.db.query(DailyScore).order_by(DailyScore.date).all()
        self.assertEqual(first.points, 100)
        self.assertEqual(second.points, 0)
        self.assertEqual(second.details["reason"], "no_valid_submission")

    def test_matching_labels_only_and_retry_without_blocking_next_round(self):
        self.labels("2026-12-22", "Audi")
        (self.files / "2026-12-20.zip").unlink()
        self.upload("2026-12-19 12:00:00", "brand\nBMW\n")
        self.assertEqual(self.tick("2026-12-23 09:00"), 1)
        self.assertEqual(self.db.query(DailyScore).one().date.day, 22)
        self.labels("2026-12-20", "BMW")
        self.assertEqual(self.tick("2026-12-23 09:01"), 1)
        self.assertEqual(self.team.total_points, 100)

    def test_partial_run_does_not_replace_recorded_scores(self):
        self.db.add(DailyScore(
            team_id=self.team.id, competition_id=self.comp.id, date=date(2026, 12, 20), points=42,
        ))
        self.db.add(Team(name="B", created_at=datetime(2026, 12, 19)))
        self.db.add(Team(name="Late", created_at=datetime(2026, 12, 20, 19)))
        self.db.commit()
        self.tick("2026-12-21 01:00")
        self.assertEqual(sorted(s.points for s in self.db.query(DailyScore)), [0, 42])
        self.assertEqual(self.tick("2026-12-21 01:01"), 0)

    def test_missing_upload_file_is_not_a_zero(self):
        path = self.upload("2026-12-19 09:00:00", "brand\nBMW\n")
        path.unlink()
        self.assertEqual(self.tick("2026-12-20 20:01"), 0)
        self.assertEqual(self.db.query(DailyScore).count(), 0)
        path.write_text("brand\nBMW\n", encoding="utf-8")
        self.assertEqual(self.tick("2026-12-20 20:02"), 1)
        self.assertEqual(self.db.query(DailyScore).one().points, 100)

    def test_failed_commit_rolls_back_completion_and_scores(self):
        with patch.object(self.db, "commit", side_effect=RuntimeError("crash")):
            self.assertEqual(self.tick("2026-12-20 20:00"), 0)
        self.assertEqual(self.db.query(DailyScore).count(), 0)
        self.assertEqual(self.db.query(EvaluationRound).filter_by(completed_at=None).count(), 2)
        self.assertEqual(self.tick("2026-12-20 20:01"), 1)

    def test_score_is_unique_even_with_two_writers(self):
        self.tick("2026-12-20 20:00")
        self.db.add(DailyScore(
            team_id=self.team.id, competition_id=self.comp.id, date=date(2026, 12, 20), points=100
        ))
        with self.assertRaises(IntegrityError):
            self.db.commit()
        self.db.rollback()
        self.assertEqual(self.db.query(DailyScore).one().points, 0)

    def test_schedule_edit_keeps_elapsed_round_and_its_boundary(self):
        self.comp.evaluation_time = "21:00"
        save_schedule(self.db, self.comp, datetime(2026, 12, 21, tzinfo=BERLIN))
        self.db.commit()
        first, second = self.db.query(EvaluationRound).order_by(EvaluationRound.date).all()
        self.assertEqual(first.deadline, datetime(2026, 12, 20, 19))
        self.assertEqual(second.starts_at, first.deadline)
        self.assertEqual(second.deadline, datetime(2026, 12, 22, 20))

    def test_past_date_added_later_cannot_discard_an_upload(self):
        self.upload("2026-12-19 10:00:00", "brand\nBMW\n")
        self.comp.evaluation_days = "2026-12-19,2026-12-20,2026-12-22"
        save_schedule(self.db, self.comp, datetime(2026, 12, 20, 12, tzinfo=BERLIN))
        self.db.commit()
        self.assertEqual(self.tick("2026-12-20 20:05"), 1)
        self.assertEqual(self.db.query(DailyScore).one().points, 100)

    def test_missing_target_values_keep_round_open_until_labels_are_fixed(self):
        self.labels("2026-12-20", "NaN")
        self.upload("2026-12-19 10:00:00", "brand\nBMW\n")
        self.assertEqual(self.tick("2026-12-20 20:05"), 0)
        self.assertEqual(self.db.query(DailyScore).count(), 0)
        self.labels("2026-12-20", "BMW")
        self.assertEqual(self.tick("2026-12-20 20:06"), 1)
        self.assertEqual(self.db.query(DailyScore).one().points, 100)

    def test_daily_schedule_across_summer_time_change(self):
        self.comp.start_date = date(2026, 3, 28)
        self.comp.end_date = date(2026, 3, 29)
        self.comp.evaluation_days = ""
        save_schedule(self.db, self.comp, datetime(2026, 3, 27, tzinfo=BERLIN))
        self.db.commit()
        first, second = self.db.query(EvaluationRound).order_by(EvaluationRound.date).all()
        self.assertEqual(first.deadline, datetime(2026, 3, 28, 19))
        self.assertEqual(second.starts_at, first.deadline)
        self.assertEqual(second.deadline, datetime(2026, 3, 29, 18))
