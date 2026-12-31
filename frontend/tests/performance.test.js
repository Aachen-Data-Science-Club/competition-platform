import test from "node:test";
import assert from "node:assert/strict";
import { berlinDate, buildSeries, formatDate, getArchive, getEvaluationDays, scoreScale } from "../src/performance.js";

const range = { start_date: "2026-03-28", end_date: "2026-03-30" };

test("the chart fits seeded scores and keeps the normal 0–100 scale", () => {
  assert.equal(scoreScale([{ points: null }, { points: 0 }]), 100);
  assert.equal(scoreScale([{ points: 100 }]), 100);
  assert.equal(scoreScale([{ points: 750 }, { points: 400 }]), 800);
  assert.equal(scoreScale([{ points: 101 }, { points: null }]), 200);
});

test("only ended challenges are archived, newest first", () => {
  const ended = { end_date: "2026-03-29", is_active: false };
  const earlier = { end_date: "2026-03-20", is_active: false };
  const today = { end_date: "2026-03-30", is_active: true };
  const future = { end_date: "2026-04-04", is_active: false };
  assert.deepEqual(getArchive([earlier, today, future, ended], "2026-03-30"), [ended, earlier]);
  assert.deepEqual(getArchive([future], "2026-03-30"), []);
});

test("Berlin calendar turns over at local midnight, including after the DST change", () => {
  assert.equal(berlinDate(new Date("2026-03-29T21:59:59Z")), "2026-03-29");
  assert.equal(berlinDate(new Date("2026-03-29T22:00:00Z")), "2026-03-30");
});

test("an empty schedule includes every date across the DST change", () => {
  assert.deepEqual(getEvaluationDays({ ...range, evaluation_days: " , " }),
    ["2026-03-28", "2026-03-29", "2026-03-30"]);
  assert.deepEqual(getEvaluationDays({ ...range, end_date: range.start_date }), [range.start_date]);
});

test("explicit dates are trimmed, unique, ordered and in range", () => {
  const evaluation_days = "2026-03-30, 2026-03-28, 2026-03-28,2026-03-31,invalid,";
  assert.deepEqual(getEvaluationDays({ ...range, evaluation_days }), ["2026-03-28", "2026-03-30"]);
});

test("missing scores remain distinct from a recorded zero", () => {
  const days = getEvaluationDays(range);
  assert.deepEqual(buildSeries(days, [{ date: days[2], points: 90 }, { date: days[0], points: 0 }]), [
    { date: days[0], points: 0 }, { date: days[1], points: null }, { date: days[2], points: 90 },
  ]);
  assert.deepEqual(buildSeries(days, []), days.map(date => ({ date, points: null })));
});

test("a later schedule edit cannot hide an existing result", () => {
  const score = { date: "2026-03-29", points: 82 };
  assert.deepEqual(buildSeries(["2026-03-30"], [score]), [score, { date: "2026-03-30", points: null }]);
});

test("the end date is inclusive, even when the cached active flag is stale", () => {
  const ended = { end_date: "2026-03-29", is_active: true };
  const lastDay = { end_date: "2026-03-30", is_active: false };
  assert.deepEqual(getArchive([lastDay, ended], "2026-03-30"), [ended]);
});

test("calendar dates are displayed without a local time zone shift", () => {
  assert.equal(formatDate("2026-01-01"), "1 Jan 2026");
  assert.equal(formatDate("2026-12-31", false), "31 Dec");
});

test("nonexistent calendar days cannot replace a valid day", () => {
  const comp = {
    start_date: "2026-02-28", end_date: "2026-03-01",
    evaluation_days: "2026-02-29, 2026-03-01",
  };
  assert.deepEqual(getEvaluationDays(comp), ["2026-03-01"]);
});
