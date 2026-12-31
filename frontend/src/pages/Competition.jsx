import { useEffect, useState } from "react";
import { api } from "../api";
import Leaderboard from "../components/Leaderboard";
import ScoreChart from "../components/ScoreChart";
import { berlinDate, buildSeries, formatDate, getArchive, getEvaluationDays } from "../performance";
import "./Competition.css";

function useRequest(load, id) {
  const [result, setResult] = useState({});

  useEffect(() => {
    let ignore = false;
    load(id).then(
      data => { if (!ignore) setResult({ data }); },
      error => { if (!ignore) setResult({ error }); },
    );
    return () => { ignore = true; };
  }, [load, id]);

  return result;
}

export default function Competition() {
  const { data: competitions, error } = useRequest(api.getCompetitions);
  const [showArchive, setShowArchive] = useState(false);
  const [archiveId, setArchiveId] = useState(null);

  if (error) return <p role="alert">Could not load challenges. Please reload the page.</p>;
  if (!competitions) return <div role="status" aria-label="Loading challenges" className="loading-spinner" />;

  const today = berlinDate();
  const active = competitions.find(c => c.is_active && c.end_date >= today);
  const archive = getArchive(competitions, today);
  const inArchive = showArchive || !active;
  const selected = archive.find(c => c.id === archiveId) ?? archive[0];
  const comp = inArchive ? selected : active;

  return (
    <div className="competition-page fade-in">
      <header className="page-header">
        <div>
          <h1>Performance</h1>
          {!inArchive && <p>{active.name}</p>}
        </div>
        {active && archive.length > 0 && (
          <div className="tabs" role="group" aria-label="Challenge view">
            <button type="button" className={inArchive ? "tab" : "tab active"}
              aria-pressed={!inArchive} onClick={() => setShowArchive(false)}>
              Active
            </button>
            <button type="button" className={inArchive ? "tab active" : "tab"}
              aria-pressed={inArchive} onClick={() => setShowArchive(true)}>
              Archive ({archive.length})
            </button>
          </div>
        )}
      </header>

      {!comp ? (
        <div className="card">No active or completed challenges yet.</div>
      ) : (
        <>
          {inArchive && (
            <ArchiveInfo comp={comp} archive={archive} onSelect={setArchiveId} />
          )}
          <TeamPerformance key={comp.id} comp={comp} today={today} inArchive={inArchive} />
          {inArchive && <FinalLeaderboard key={"board-" + comp.id} id={comp.id} />}
        </>
      )}
    </div>
  );
}

function ArchiveInfo({ comp, archive, onSelect }) {
  const showYear = comp.start_date.slice(0, 4) !== comp.end_date.slice(0, 4);
  const dates = comp.evaluation_days?.split(",").some(day => day.trim())
    ? getEvaluationDays(comp).map(day => formatDate(day, showYear)).join(", ")
    : "Every day";

  return (
    <section className="card archive-info">
      <div className="card-header">
        <h2>Challenge Archive</h2>
        <select className="input" aria-label="Archived challenge" value={comp.id}
          onChange={event => onSelect(Number(event.target.value))}>
          {archive.map(c => (
            <option key={c.id} value={c.id}>{c.name} · {formatDate(c.end_date)}</option>
          ))}
        </select>
      </div>
      {comp.description && <p>{comp.description}</p>}
      <dl>
        <div>
          <dt>Start / end date</dt>
          <dd>{formatDate(comp.start_date)} – {formatDate(comp.end_date)}</dd>
        </div>
        <div>
          <dt>Evaluation days · {comp.evaluation_time}</dt>
          <dd>{dates || "None"}</dd>
        </div>
        <div>
          <dt>Required predictions</dt>
          <dd>{comp.required_predictions.map(f => f.field).join(", ") || "None"}</dd>
        </div>
      </dl>
    </section>
  );
}

function TeamPerformance({ comp, today, inArchive }) {
  const { data: scores, error } = useRequest(api.getMyScores, comp.id);
  if (error) return <p role="alert">Could not load your team scores.</p>;
  if (!scores) return <div role="status" aria-label="Loading team scores" className="loading-spinner" />;

  const days = buildSeries(getEvaluationDays(comp), scores);
  const daysLeft = (Date.parse(comp.end_date) - Date.parse(today)) / 86400000;
  const total = scores.reduce((sum, score) => sum + score.points, 0);
  const best = scores.length ? Math.max(...scores.map(score => score.points)) : "—";

  return (
    <>
      <div className={inArchive ? "grid-2" : "grid-3"}>
        <div className="stat-card">
          <span className="stat-label">Your Total Points</span>
          <span className="stat-value accent">{total}</span>
        </div>
        <div className="stat-card">
          <span className="stat-label">Best Daily Score</span>
          <span className="stat-value">{best}</span>
        </div>
        {!inArchive && (
          <div className="stat-card">
            <span className="stat-label">Days Remaining</span>
            <span className="stat-value">{daysLeft}</span>
          </div>
        )}
      </div>
      <section className="card">
        <div className="card-header">
          <h2>Points by Evaluation Day</h2>
          <span className="score-count">
            {scores.length} of {days.length} {days.length === 1 ? "day" : "days"} scored
          </span>
        </div>
        <ScoreChart days={days} />
      </section>
    </>
  );
}

function FinalLeaderboard({ id }) {
  const { data, error } = useRequest(api.getCompetitionLeaderboard, id);
  if (error) return <p role="alert">Could not load the final leaderboard.</p>;
  if (!data) return <div role="status" aria-label="Loading final leaderboard" className="loading-spinner" />;

  return (
    <section className="card">
      <div className="card-header"><h2>Final Leaderboard</h2></div>
      {data.length ? <Leaderboard entries={data} pointsKey="competition_points" /> : <p>No rankings were recorded.</p>}
    </section>
  );
}
