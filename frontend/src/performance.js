// Match the competition calendar, regardless of the viewer's time zone.
const berlin = new Intl.DateTimeFormat("sv-SE", { timeZone: "Europe/Berlin" });
const shortDate = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", timeZone: "UTC" });

export function berlinDate(now = new Date()) {
  return berlin.format(now);
}

export function formatDate(date, showYear = true) {
  const day = shortDate.format(new Date(date));
  return showYear ? day + " " + date.slice(0, 4) : day;
}

export function getArchive(competitions, today) {
  return competitions
    .filter(comp => comp.end_date < today)
    .sort((a, b) => b.end_date.localeCompare(a.end_date));
}

export function getEvaluationDays({ start_date, end_date, evaluation_days }) {
  const dates = (evaluation_days || "").split(",").map(d => d.trim()).filter(Boolean);
  if (dates.length) {
    return [...new Set(dates)].filter(d =>
      d >= start_date && d <= end_date && /^\d{4}-\d{2}-\d{2}$/.test(d) &&
      Number.isFinite(Date.parse(d)) && new Date(d).toISOString().startsWith(d)
    ).sort();
  }

  // An empty schedule means every day, including both endpoints.
  const days = [];
  const end = Date.parse(end_date);
  for (let t = Date.parse(start_date); t <= end; t += 86400000) {
    days.push(new Date(t).toISOString().slice(0, 10));
  }
  return days;
}

export function buildSeries(days, scores) {
  const points = new Map(scores.map(score => [score.date, score.points]));
  // Retain results even if an admin has since edited the schedule.
  const dates = new Set([...days, ...points.keys()]);
  return [...dates].sort().map(date => ({ date, points: points.get(date) ?? null }));
}

// Older and seeded challenges can award more than 100 points per day.
export function scoreScale(days) {
  const peak = days.reduce((max, day) => Math.max(max, day.points ?? 0), 100);
  return Math.ceil(peak / 100) * 100;
}
