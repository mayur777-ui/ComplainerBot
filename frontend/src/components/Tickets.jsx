import { useState, useEffect, useCallback } from "react";
import { api } from "../api";

const STATUSES = ["open", "in_progress", "closed"];

function TicketDetails({ ticketId }) {
  const [comments, setComments] = useState([]);
  const [history, setHistory] = useState([]);
  const [author, setAuthor] = useState("");
  const [comment, setComment] = useState("");
  const [error, setError] = useState(null);

  const load = useCallback(() => {
    Promise.all([api.getTicketComments(ticketId), api.getTicketHistory(ticketId)])
      .then(([c, h]) => {
        setComments(c);
        setHistory(h);
      })
      .catch((err) => setError(err.message));
  }, [ticketId]);

  useEffect(load, [load]);

  async function handleAdd(e) {
    e.preventDefault();
    if (!author.trim() || !comment.trim()) return;
    try {
      await api.addTicketComment(ticketId, author.trim(), comment.trim());
      setComment("");
      load();
    } catch (err) {
      setError(err.message);
    }
  }

  return (
    <div className="ticket-comments">
      {error && <div className="chat-error">{error}</div>}
      {history.length > 0 && (
        <div className="timeline">
          <div className="timeline-label">Audit trail</div>
          {history.map((ev) => (
            <div key={ev.id} className="timeline-row">
              <span className="badge">{ev.status}</span>
              <span>{ev.note || "Updated"}</span>
            </div>
          ))}
        </div>
      )}
      <div className="timeline-label">Comments ({comments.length})</div>
      {comments.length === 0 && <p className="chat-empty">No comments yet.</p>}
      {comments.map((c) => (
        <div key={c.id} className="ticket-comment">
          <strong>{c.author}</strong> — {c.comment}
        </div>
      ))}
      <form className="ticket-comment-form" onSubmit={handleAdd}>
        <input placeholder="Your name" value={author} onChange={(e) => setAuthor(e.target.value)} />
        <input placeholder="Add a follow-up comment…" value={comment} onChange={(e) => setComment(e.target.value)} />
        <button type="submit">Add comment</button>
      </form>
    </div>
  );
}

export default function Tickets() {
  const [tickets, setTickets] = useState([]);
  const [statusFilter, setStatusFilter] = useState("");
  const [deptFilter, setDeptFilter] = useState("");
  const [search, setSearch] = useState("");
  const [expanded, setExpanded] = useState(null);
  const [error, setError] = useState(null);

  const load = useCallback(async () => {
    try {
      const params = statusFilter ? { status: statusFilter } : {};
      setTickets(await api.listTickets(params));
    } catch (err) {
      setError(err.message);
    }
  }, [statusFilter]);

  useEffect(() => {
    load();
  }, [load]);

  async function handleStatusChange(id, status) {
    try {
      await api.updateTicketStatus(id, status);
      load();
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleExport() {
    try {
      const blob = await api.exportTicketsCsv();
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = "tickets.csv";
      link.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(err.message);
    }
  }

  const departments = Array.from(new Set(tickets.map((t) => t.department).filter(Boolean))).sort();
  const visible = tickets.filter((t) => {
    if (deptFilter && t.department !== deptFilter) return false;
    if (search.trim()) {
      const q = search.trim().toLowerCase();
      return (
        (t.title || "").toLowerCase().includes(q) ||
        (t.description || "").toLowerCase().includes(q) ||
        (t.id || "").toLowerCase().includes(q)
      );
    }
    return true;
  });

  const openCount = tickets.filter((t) => t.status === "open").length;
  const inProgCount = tickets.filter((t) => t.status === "in_progress").length;
  const highCount = tickets.filter((t) => t.priority === "high").length;

  return (
    <div className="panel">
      <div className="stats-grid">
        <div className="stat-card">
          <span className="stat-label">Total</span>
          <strong className="stat-value">{tickets.length}</strong>
        </div>
        <div className="stat-card">
          <span className="stat-label">Open</span>
          <strong className="stat-value">{openCount}</strong>
        </div>
        <div className="stat-card">
          <span className="stat-label">In Progress</span>
          <strong className="stat-value">{inProgCount}</strong>
        </div>
        <div className="stat-card">
          <span className="stat-label">High Priority</span>
          <strong className="stat-value stat-value--danger">{highCount}</strong>
        </div>
      </div>

      <div className="panel-controls">
        <input
          placeholder="Search ID, title, or details…"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
        <select value={deptFilter} onChange={(e) => setDeptFilter(e.target.value)}>
          <option value="">All departments</option>
          {departments.map((d) => (
            <option key={d} value={d}>
              {d}
            </option>
          ))}
        </select>
        <div className="filter-pills" role="group" aria-label="Filter tickets by status">
          <button
            type="button"
            className={`filter-pill ${statusFilter === "" ? "filter-pill--active" : ""}`}
            onClick={() => setStatusFilter("")}
          >
            All
          </button>
          {STATUSES.map((s) => (
            <button
              key={s}
              type="button"
              className={`filter-pill ${statusFilter === s ? "filter-pill--active" : ""}`}
              onClick={() => setStatusFilter(s)}
            >
              {s.replace("_", " ")}
            </button>
          ))}
        </div>
        <button type="button" className="export-link" onClick={handleExport}>
          Export CSV
        </button>
      </div>

      {error && <div className="chat-error">{error}</div>}

      <div className="ticket-board">
        {visible.map((t) => (
          <div key={t.id} className={`ticket-card ticket-card--${t.priority}`}>
            <div className="ticket-card-header">
              <div className="badge-row">
                <span className="ticket-id">{t.id}</span>
                {t.notion_page_id && (
                  <a
                    className="notion-link"
                    href={`https://www.notion.so/${t.notion_page_id.replace(/-/g, "")}`}
                    target="_blank"
                    rel="noreferrer"
                  >
                    Notion ↗
                  </a>
                )}
              </div>
              <div className="badge-row">
                {t.department && <span className="badge">{t.department}</span>}
                <span className={`badge badge--${t.priority}`}>{t.priority}</span>
              </div>
            </div>
            <div className="ticket-title">{t.title}</div>
            <div className="ticket-desc">{t.description}</div>
            <div className="ticket-card-footer">
              <select value={t.status} onChange={(e) => handleStatusChange(t.id, e.target.value)}>
                {STATUSES.map((s) => (
                  <option key={s} value={s}>
                    {s}
                  </option>
                ))}
              </select>
              <button type="button" className="btn-secondary" onClick={() => setExpanded(expanded === t.id ? null : t.id)}>
                {expanded === t.id ? "Hide details" : "Details & Trail"}
              </button>
            </div>
            {expanded === t.id && <TicketDetails ticketId={t.id} />}
          </div>
        ))}
        {visible.length === 0 && <p className="chat-empty">No tickets match the current filter.</p>}
      </div>
    </div>
  );
}
