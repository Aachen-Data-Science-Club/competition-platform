import { formatDate, scoreScale } from "../performance";
import "./ScoreChart.css";

export default function ScoreChart({ days }) {
  if (!days.length) return <p>No evaluation days scheduled.</p>;

  const year = days[0].date.slice(0, 4);
  const showYear = days.at(-1).date.slice(0, 4) !== year;
  const maximum = scoreScale(days);

  return (
    <figure className="score-chart">
      <div className="score-scale" aria-hidden="true">
        <span>Points</span>
        {[100, 75, 50, 25, 0].map(tick => (
          <span key={tick} style={{ bottom: tick + "%" }}>{maximum * tick / 100}</span>
        ))}
      </div>
      <ol aria-label="Team points by evaluation date" tabIndex={0}>
        {days.map(({ date, points }) => {
          const label = points === null ? "No score recorded" : points + (points === 1 ? " point" : " points");
          const title = formatDate(date) + " · " + label;
          return (
            <li key={date} title={title} aria-label={title}>
              <div className="score-column">
                <div className="score-bar" style={{ height: (points ?? 0) * 100 / maximum + "%" }}>
                  <span>{points ?? "—"}</span>
                </div>
              </div>
              <time dateTime={date}>
                {formatDate(date, false)}
                {showYear && <small>{date.slice(0, 4)}</small>}
              </time>
            </li>
          );
        })}
      </ol>
      <figcaption>
        Evaluation date{!showYear && " (" + year + ")"}
        {days.some(day => day.points === null) && <span>— No score recorded</span>}
      </figcaption>
    </figure>
  );
}
