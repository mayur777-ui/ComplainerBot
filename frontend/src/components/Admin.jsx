import { useState, useEffect, useCallback } from "react";
import { api } from "../api";

function RefreshIcon() {
  return (
    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <polyline points="23 4 23 10 17 10" />
      <path d="M20.49 15a9 9 0 1 1-2.12-9.36L23 10" />
    </svg>
  );
}

const STATUS_LABELS = {
  open: "Open",
  in_progress: "In Progress",
  closed: "Closed",
};

export default function Admin() {
  const [tickets, setTickets] = useState([]);
  const [leaveRequests, setLeaveRequests] = useState([]);
  const [loading, setLoading] = useState(true);
  const [message, setMessage] = useState(null);
  const [error, setError] = useState(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [t, lr] = await Promise.all([
        api.listTickets({ limit: 50 }),
        api.listLeaveRequests("pending"),
      ]);
      setTickets(t);
      setLeaveRequests(lr);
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

  async function handleEscalate() {
    try {
      const res = await api.escalateSla();
      setMessage(`SLA sweep complete: ${res.escalated?.length || 0} ticket(s) escalated.`);
      load();
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleDeleteTicket(id) {
    try {
      await api.deleteTicket(id);
      setMessage(`Deleted ticket ${id}.`);
      load();
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleLeaveDecision(id, action) {
    try {
      await api.decideLeave(id, action);
      setMessage(`Leave request ${id} ${action}d.`);
      load();
    } catch (err) {
      setError(err.message);
    }
  }

  const openCount = tickets.filter((t) => t.status === "open").length;

  return (
    <div className="panel">
      <div className="panel-header">
        <div className="panel-title-group">
          <h2>Admin Console</h2>
          <p className="app-subtitle">Review pending leave requests, SLA escalations, and tickets.</p>
        </div>
        <div className="panel-controls">
          <div className="tooltip-wrap">
            <button
              type="button"
              aria-describedby="sla-sweep-tooltip"
              onClick={handleEscalate}
            >
              Run SLA Sweep
            </button>
            <span id="sla-sweep-tooltip" role="tooltip" className="tooltip-content">
              Checks open tickets for missed SLA deadlines and escalates overdue items.
            </span>
          </div>
          <button type="button" className="btn-secondary" onClick={load} disabled={loading}>
            <RefreshIcon />
            Refresh
          </button>
        </div>
      </div>

      <div className="stats-row">
        <div className="stat-card">
          <span className="stat-label">Pending Leave Requests</span>
          <span className="stat-value">{leaveRequests.length}</span>
        </div>
        <div className="stat-card">
          <span className="stat-label">Open Tickets</span>
          <span className="stat-value">{openCount}</span>
        </div>
        <div className="stat-card">
          <span className="stat-label">Total Tickets</span>
          <span className="stat-value">{tickets.length}</span>
        </div>
      </div>

      {message && (
        <div className="alert alert--success" role="status">
          <span>{message}</span>
          <button type="button" className="btn-ghost btn-sm" onClick={() => setMessage(null)}>
            Dismiss
          </button>
        </div>
      )}
      {error && (
        <div className="alert alert--error" role="alert">
          <span>{error}</span>
          <button type="button" className="btn-ghost btn-sm" onClick={() => setError(null)}>
            Dismiss
          </button>
        </div>
      )}

      <h3 className="section-heading">Pending Leave Requests ({leaveRequests.length})</h3>
      <div className="ticket-board">
        {leaveRequests.map((lr) => (
          <div key={lr.id} className="ticket-card">
            <div className="ticket-card-header">
              <span className="ticket-id">{lr.id}</span>
              <span className="badge">{lr.days} day(s)</span>
            </div>
            <div className="ticket-title">{lr.employee_name || lr.employee_id}</div>
            <div className="ticket-card-actions">
              <button
                type="button"
                className="btn-success btn-sm"
                onClick={() => handleLeaveDecision(lr.id, "approve")}
              >
                Approve
              </button>
              <button
                type="button"
                className="btn-danger-outline btn-sm"
                onClick={() => handleLeaveDecision(lr.id, "reject")}
              >
                Reject
              </button>
            </div>
          </div>
        ))}
        {!loading && leaveRequests.length === 0 && (
          <div className="empty-state">No pending leave requests.</div>
        )}
      </div>

      <h3 className="section-heading">All Tickets ({tickets.length})</h3>
      <div className="ticket-board">
        {tickets.map((t) => (
          <div key={t.id} className={`ticket-card ticket-card--${t.priority}`}>
            <div className="ticket-card-header">
              <span className="ticket-id">{t.id}</span>
              <span className={`badge badge--${t.priority}`}>
                {STATUS_LABELS[t.status] || t.status}
              </span>
            </div>
            <div className="ticket-title">{t.title}</div>
            <div className="ticket-card-footer">
              <span className="app-subtitle">{t.department}</span>
              <button
                type="button"
                className="btn-danger-outline btn-sm"
                onClick={() => handleDeleteTicket(t.id)}
              >
                Delete
              </button>
            </div>
          </div>
        ))}
        {!loading && tickets.length === 0 && (
          <div className="empty-state">No tickets found.</div>
        )}
      </div>
    </div>
  );
}
