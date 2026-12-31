import sys
import os
import time
import math
from datetime import datetime, timedelta, timezone
import zipfile
import pandas as pd
from sqlalchemy import func

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from api.models.database import SessionLocal
from api.models.competition import Competition, EvaluationRound
from api.evaluation_rounds import BERLIN, utc
from api.models.submission import Submission
from api.models.team import Team
from api.models.score import DailyScore

MAX_CELL_POINTS = 1.0

BOOL_TRUE = {"true", "yes", "y", "t"}
BOOL_FALSE = {"false", "no", "n", "f"}
ID_COLUMN_NAMES = {"filename", "pure_filename", "id", "sofifa_id"}


def _read_csv_from_zip(zip_path):
    with zipfile.ZipFile(zip_path, "r") as z:
        for item in z.infolist():
            if item.filename.endswith(".csv") and "__MACOSX" not in item.filename:
                with z.open(item.filename) as f:
                    return pd.read_csv(f)
    return None


def _normalize_key(val, is_filename=False):
    if pd.isna(val):
        return ""
    if is_filename:
        return os.path.basename(str(val).strip())
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        if math.isfinite(float(val)) and float(val).is_integer():
            return str(int(val))
    s = str(val).strip()
    try:
        f = float(s)
        if math.isfinite(f) and f.is_integer():
            return str(int(f))
    except ValueError:
        pass
    return s


def _parse_numeric(val):
    if pd.isna(val):
        return None
    if isinstance(val, bool):
        return 1.0 if val else 0.0
    if isinstance(val, (int, float)):
        f = float(val)
        return f if math.isfinite(f) else None
    s = str(val).strip().lower()
    if s in BOOL_TRUE:
        return 1.0
    if s in BOOL_FALSE:
        return 0.0
    try:
        f = float(s)
        return f if math.isfinite(f) else None
    except ValueError:
        return None


def score_cell(pred_val, true_val, spec=None):
    if pd.isna(true_val) or pd.isna(pred_val):
        return 0.0
    if str(pred_val).strip() == "":
        return 0.0

    t_num = _parse_numeric(true_val)
    p_num = _parse_numeric(pred_val)

    if t_num is not None:
        if p_num is None:
            return 0.0
        if spec and spec.get("type") == "boolean" and t_num in (0.0, 1.0) and p_num in (0.0, 1.0):
            return MAX_CELL_POINTS if t_num == p_num else 0.0
        if t_num == p_num:
            return MAX_CELL_POINTS
        if t_num == 0.0:
            return max(0.0, 1.0 - abs(p_num)) * MAX_CELL_POINTS
        return max(0.0, 1.0 - abs(p_num - t_num) / abs(t_num)) * MAX_CELL_POINTS

    t_str = str(true_val).strip().lower()
    p_str = str(pred_val).strip().lower()
    return MAX_CELL_POINTS if t_str == p_str else 0.0


def _resolve_target_columns(labels_df, active_comp, daily_datasets):
    col_map = {c.strip().lower(): c for c in labels_df.columns}
    schema = active_comp.required_predictions or []
    target_specs = {}

    for item in schema:
        field_name = (item.get("field") or "").strip().lower()
        if field_name in col_map and field_name not in ID_COLUMN_NAMES:
            actual_col = col_map[field_name]
            target_specs[actual_col] = item

    if target_specs:
        return target_specs

    unlabeled_path = (daily_datasets or {}).get("unlabeled")
    if unlabeled_path and os.path.exists(unlabeled_path):
        try:
            unlabeled_df = _read_csv_from_zip(unlabeled_path)
            if unlabeled_df is not None:
                unlabeled_cols = {c.strip().lower() for c in unlabeled_df.columns}
                diff_cols = [c for c in labels_df.columns if c.strip().lower() not in unlabeled_cols]
                if diff_cols:
                    return {c: {"field": c, "type": "range"} for c in diff_cols}
        except Exception:
            pass

    fallback_cols = [c for c in labels_df.columns if c.strip().lower() not in ID_COLUMN_NAMES]
    return {c: {"field": c, "type": "range"} for c in fallback_cols}


def _find_join_column(labels_df, sub_df, target_cols):
    sub_col_map = {c.strip().lower(): c for c in sub_df.columns}
    target_lower = {c.strip().lower() for c in target_cols}

    for fname in ["filename", "pure_filename"]:
        if fname in sub_col_map and fname not in target_lower:
            for c in labels_df.columns:
                if c.strip().lower() == fname:
                    return c, sub_col_map[fname], True

    for pname in ["id", "sofifa_id"]:
        if pname in sub_col_map and pname not in target_lower:
            for c in labels_df.columns:
                if c.strip().lower() == pname and labels_df[c].notna().all() and labels_df[c].is_unique:
                    return c, sub_col_map[pname], False

    for c in labels_df.columns:
        c_low = c.strip().lower()
        if c_low in target_lower or c_low not in sub_col_map:
            continue
        if c_low.endswith("_id") and labels_df[c].notna().all() and labels_df[c].is_unique:
            return c, sub_col_map[c_low], False

    return None, None, False


def _round_labels(comp, day):
    datasets = comp.evaluation_datasets or {}
    daily = datasets.get(day.isoformat(), {})
    # A legacy shared file is only valid if there are no round-specific files.
    path = daily.get("labeled") if datasets else comp.test_data_path
    if not path:
        raise ValueError(f"No labels configured for {day}")
    labels = _read_csv_from_zip(path)
    if labels is None or labels.empty:
        raise ValueError(f"No label rows for {day}")
    targets = _resolve_target_columns(labels, comp, daily)
    required = {field["field"].strip().lower() for field in comp.required_predictions or []}
    if not targets or not required.issubset({name.strip().lower() for name in targets}):
        raise ValueError(f"Missing target columns for {day}")
    if not labels[list(targets)].notna().any().any():
        raise ValueError(f"No target values for {day}")
    return labels, targets


def _score_predictions(labels_df, target_specs, sub_df):
    target_cols = list(target_specs)
    label_rows = labels_df.to_dict("records")
    sub_col_map = {c.strip().lower(): c for c in sub_df.columns}
    sub_rows = sub_df.to_dict("records")

    true_key_col, sub_key_col, is_filename = _find_join_column(labels_df, sub_df, target_cols)

    if true_key_col and sub_key_col:
        true_records = {}
        for row in label_rows:
            k = _normalize_key(row[true_key_col], is_filename)
            if k:
                true_records[k] = row
        sub_records = {}
        for row in sub_rows:
            k = _normalize_key(row[sub_key_col], is_filename)
            if k:
                sub_records[k] = row
    else:
        true_records = {i: row for i, row in enumerate(label_rows)}
        sub_records = {i: row for i, row in enumerate(sub_rows)}

    total_correct = 0.0
    total_cells = 0
    total_matches = 0
    column_correct = {col: 0.0 for col in target_cols}
    column_totals = {col: 0 for col in target_cols}

    for key, true_row in true_records.items():
        sub_row = sub_records.get(key)
        if sub_row is not None:
            total_matches += 1
        for col in target_cols:
            if pd.isna(true_row[col]):
                continue
            total_cells += 1
            column_totals[col] += 1
            if sub_row is None:
                continue
            sub_col = sub_col_map.get(col.strip().lower())
            if sub_col is None:
                continue
            cell_score = score_cell(sub_row[sub_col], true_row[col], target_specs.get(col))
            total_correct += cell_score
            column_correct[col] += cell_score

    percentage = (total_correct / total_cells) * 100.0 if total_cells > 0 else 0.0
    points = int(round(percentage))
    details = {
        "matched_rows": total_matches,
        "total_cells": total_cells,
        "accuracy_percent": round(percentage, 2),
        "target_columns": {
            col: round((column_correct[col] / column_totals[col]) * 100.0, 2) if column_totals[col] > 0 else 0.0
            for col in target_cols
        },
    }
    return points, details


def _boundary(utc_time):
    # Match SQLite CURRENT_TIMESTAMP. A ".000000" suffix would incorrectly
    # include a submission at the exact end of a half-open interval.
    return utc_time.isoformat(" ", timespec="seconds")


def _team_result(db, team_id, slot, labels, targets):
    submissions = db.query(Submission).filter(
        Submission.team_id == team_id,
        Submission.competition_id == slot.competition_id,
        Submission.submitted_at >= _boundary(slot.starts_at),
        Submission.submitted_at < _boundary(slot.deadline),
    ).order_by(Submission.submitted_at.desc(), Submission.id.desc())

    required = {name.strip().lower() for name in targets}
    for submission in submissions:
        try:
            predictions = pd.read_csv(submission.file_path)
        except (pd.errors.EmptyDataError, pd.errors.ParserError, UnicodeDecodeError):
            continue
        if predictions.empty or not required.issubset({c.strip().lower() for c in predictions}):
            continue
        points, details = _score_predictions(labels, targets, predictions)
        return points, {**details, "submission_id": submission.id}
    return 0, {"reason": "no_valid_submission"}


def _evaluate_round(db, slot, now):
    comp = db.get(Competition, slot.competition_id)
    labels, targets = _round_labels(comp, slot.date)
    recorded = db.query(DailyScore.team_id).filter_by(competition_id=comp.id, date=slot.date)
    teams = db.query(Team).filter(
        Team.created_at < _boundary(slot.deadline), ~Team.id.in_(recorded)
    ).all()

    # Build results before writing so that CSV processing does not hold a
    # SQLite write lock. Existing scores from a partial run are immutable.
    results = []
    for team in teams:
        points, details = _team_result(db, team.id, slot, labels, targets)
        results.append(DailyScore(
            competition_id=comp.id, date=slot.date, team_id=team.id, points=points, details=details
        ))

    # Claim and save in one transaction. A concurrent worker can only win
    # once. Any failure rolls the completion marker back along with the scores.
    claimed = db.query(EvaluationRound).filter_by(
        competition_id=comp.id, date=slot.date, completed_at=None, deadline=slot.deadline
    ).update({"completed_at": utc(now)}, synchronize_session=False)
    if not claimed:
        db.rollback()
        return False

    db.add_all(results)
    db.flush()
    if teams:
        totals = dict(
            db.query(DailyScore.team_id, func.sum(DailyScore.points))
            .filter(DailyScore.team_id.in_([t.id for t in teams]))
            .group_by(DailyScore.team_id).all()
        )
        for team in teams:
            team.total_points = int(totals[team.id])
    db.commit()
    return True


def evaluate_due_rounds(db, now, competition_id=None):
    due = db.query(EvaluationRound.competition_id, EvaluationRound.date).filter(
        EvaluationRound.completed_at.is_(None), EvaluationRound.deadline <= utc(now)
    )
    if competition_id is not None:
        due = due.filter_by(competition_id=competition_id)

    count = 0
    for comp_id, day in due.order_by(EvaluationRound.deadline).all():
        key = f"competition {comp_id} on {day}"
        try:
            slot = db.get(EvaluationRound, (comp_id, day))
            if not slot or slot.completed_at is not None:
                continue
            scheduled = slot.deadline.replace(tzinfo=timezone.utc).astimezone(BERLIN)
            if utc(now) >= slot.deadline + timedelta(minutes=1):
                print(f"Catching up {key}: scheduled {scheduled:%H:%M}, now {now:%Y-%m-%d %H:%M}", flush=True)
            if _evaluate_round(db, slot, now):
                print(f"Completed {key}", flush=True)
                count += 1
        except Exception as exc:
            db.rollback()
            print(f"Evaluation failed for {key}, will retry: {exc}", flush=True)
    return count


def run_single_evaluation(db, active_comp):
    """Run the admin trigger for one competition, respecting its deadlines."""
    return evaluate_due_rounds(db, datetime.now(BERLIN), active_comp.id)


def run_evaluator():
    print("Evaluator started. Waiting for evaluation times...", flush=True)

    while True:
        try:
            with SessionLocal() as db:
                evaluate_due_rounds(db, datetime.now(BERLIN))
        except Exception as e:
            print(f"Error during evaluation check: {e}", flush=True)

        now = datetime.now()
        seconds_to_sleep = 60 - now.second - (now.microsecond / 1_000_000)
        time.sleep(seconds_to_sleep)


if __name__ == "__main__":
    run_evaluator()
