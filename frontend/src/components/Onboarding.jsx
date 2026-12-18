import { useState, useEffect, useCallback } from "react";
import { api } from "../api";

export default function Onboarding({ onCompleted }) {
  const [tasks, setTasks] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      setTasks(await api.getOnboarding());
      setError(null);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function toggleTask(task) {
    const next = task.status === "done" ? "pending" : "done";
    try {
      const updated = await api.updateOnboardingTask(task.id, next);
      setTasks((prev) => prev.map((t) => (t.id === task.id ? updated : t)));
      if (updated.onboarding_completed && onCompleted) {
        onCompleted();
      }
    } catch (err) {
      setError(err.message);
    }
  }

  const completed = tasks.filter((t) => t.status === "done").length;
  const total = tasks.length;
  const pct = total ? Math.round((completed / total) * 100) : 0;

  return (
    <div className="panel">
      <div className="summary-card">
        <div className="summary-card-top">
          <div>
            <h3>New Joiner Onboarding</h3>
            <p className="app-subtitle">Complete your Day-1 &amp; Week-1 setup tasks.</p>
          </div>
          <div className="progress-stat">
            <strong>{pct}%</strong>
            <span>{completed} of {total} completed</span>
          </div>
        </div>
        <div className="progress-track" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}>
          <div className="progress-fill" style={{ width: `${pct}%` }} />
        </div>
      </div>

      {error && <div className="chat-error">{error}</div>}
      {loading && <p className="chat-empty">Loading checklist…</p>}

      <div className="checklist">
        {tasks.map((t) => {
          const isDone = t.status === "done";
          return (
            <div key={t.id} className={`checklist-item ${isDone ? "checklist-item--done" : ""}`}>
              <button
                type="button"
                className={`check-toggle ${isDone ? "check-toggle--done" : ""}`}
                onClick={() => toggleTask(t)}
                aria-label={isDone ? `Mark ${t.title} pending` : `Mark ${t.title} done`}
              >
                {isDone ? "✓" : ""}
              </button>
              <div className="checklist-body">
                <div className="checklist-title">{t.title}</div>
                <div className="checklist-meta">
                  <span className="ticket-id">{t.id}</span>
                  <span className="badge">{t.category || "General"}</span>
                </div>
              </div>
              <span className={`badge ${isDone ? "badge--low" : "badge--medium"}`}>
                {isDone ? "Completed" : "Pending"}
              </span>
            </div>
          );
        })}
        {!loading && tasks.length === 0 && <p className="chat-empty">No onboarding tasks assigned yet.</p>}
      </div>
    </div>
  );
}
