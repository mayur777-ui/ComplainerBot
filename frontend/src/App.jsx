import { useState } from "react";
import Chat from "./components/Chat";
import Tickets from "./components/Tickets";
import Onboarding from "./components/Onboarding";
import Employees from "./components/Employees";
import Admin from "./components/Admin";
import { api, getStoredAuth, setStoredAuth } from "./api";
import "./App.css";

function IconChat() {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
      <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" />
    </svg>
  );
}

function IconTicket() {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
      <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
      <polyline points="14 2 14 8 20 8" />
      <line x1="16" y1="13" x2="8" y2="13" />
      <line x1="16" y1="17" x2="8" y2="17" />
    </svg>
  );
}

function IconChecklist() {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
      <polyline points="9 11 12 14 22 4" />
      <path d="M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11" />
    </svg>
  );
}

function IconUsers() {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
      <path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2" />
      <circle cx="9" cy="7" r="4" />
      <path d="M23 21v-2a4 4 0 0 0-3-3.87" />
      <path d="M16 3.13a4 4 0 0 1 0 7.75" />
    </svg>
  );
}

function IconShield() {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
      <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z" />
    </svg>
  );
}

const TAB_META = {
  chat: { title: "Grievance & Policy Desk", sub: "Ask policy questions, file complaints, or check onboarding." },
  tickets: { title: "Case Tracker", sub: "Monitor status, audit trail, and follow-up comments." },
  onboarding: { title: "Employee Onboarding", sub: "Track Day-1 & Week-1 setup tasks." },
  employees: { title: "Employee Directory", sub: "Manage employees and trigger new-joiner onboarding." },
  admin: { title: "Admin Operations", sub: "SLA escalation, leave approvals, and ticket controls." },
};

function initials(name) {
  return (name || "U")
    .split(" ")
    .filter(Boolean)
    .slice(0, 2)
    .map((p) => p[0].toUpperCase())
    .join("");
}

function LoginForm({ onLogin }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  async function handleSubmit(e) {
    e.preventDefault();
    setLoading(true);
    setError(null);
    try {
      const data = await api.login(email.trim(), password);
      setStoredAuth(data);
      onLogin(data);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="login-split">
      <div className="login-hero">
        <div className="login-hero-brand">
          <span className="brand-mark">
            <IconChat />
          </span>
          <span>Complainer</span>
        </div>
        <div>
          <h2>Employee Grievance &amp; Onboarding Portal</h2>
          <p className="login-hero-copy">
            Resolve workplace issues faster with AI-assisted routing, policy search, Day-1 onboarding checklists, and live Notion case tracking.
          </p>
        </div>
        <ul className="login-features">
          <li><span className="feature-dot" />Instant HR &amp; IT policy answers with source citations</li>
          <li><span className="feature-dot" />Automatic priority &amp; department routing synced to Notion</li>
          <li><span className="feature-dot" />Private per-employee case tracking &amp; Day-1 onboarding</li>
        </ul>
      </div>

      <div className="login-box">
        <h3>Sign in</h3>
        <p className="app-subtitle">Enter your work email or pick a demo account.</p>
        <form className="login-form" onSubmit={handleSubmit}>
          <label className="field-label">
            Work email
            <input
              type="email"
              placeholder="priya@nexus.io"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              required
            />
          </label>
          <label className="field-label">
            Password
            <input
              type="password"
              placeholder="Enter password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
            />
          </label>
          {error && <div className="chat-error">{error}</div>}
          <button type="submit" disabled={loading}>
            {loading ? "Signing in…" : "Sign in"}
          </button>
        </form>
        <div className="login-divider">Quick demo access</div>
        <div className="login-presets">
          <button
            type="button"
            className="btn-secondary"
            onClick={() => {
              setEmail("priya@nexus.io");
              setPassword("user123");
            }}
          >
            Employee (User)
          </button>
          <button
            type="button"
            className="btn-secondary"
            onClick={() => {
              setEmail("admin@nexus.io");
              setPassword("admin123");
            }}
          >
            Admin
          </button>
        </div>
      </div>
    </div>
  );
}

function App() {
  const [auth, setAuth] = useState(() => getStoredAuth());
  const [tab, setTab] = useState("chat");

  function handleLogout() {
    setStoredAuth(null);
    setAuth(null);
    setTab("chat");
  }

  if (!auth) {
    return (
      <div className="login-page">
        <LoginForm onLogin={setAuth} />
      </div>
    );
  }

  const navItems = [
    { key: "chat", label: "Desk", icon: <IconChat /> },
    { key: "tickets", label: auth.role === "admin" ? "All Tickets" : "My Tickets", icon: <IconTicket /> },
    ...(auth.is_new_joiner ? [{ key: "onboarding", label: "Onboarding", icon: <IconChecklist /> }] : []),
    ...(auth.role === "admin"
      ? [
          { key: "employees", label: "Employees", icon: <IconUsers /> },
          { key: "admin", label: "Admin", icon: <IconShield /> },
        ]
      : []),
  ];

  const meta = TAB_META[tab] || TAB_META.chat;

  return (
    <div className="shell">
      <aside className="sidebar">
        <div className="sidebar-brand">
          <span className="brand-mark">
            <IconChat />
          </span>
          <div>
            <div className="brand-title">Complainer</div>
            <div className="brand-sub">Grievance &amp; Onboarding</div>
          </div>
        </div>

        <div className="nav-section-label">Workspace</div>
        <nav className="nav-list" aria-label="Primary navigation">
          {navItems.map((item) => (
            <button
              key={item.key}
              type="button"
              className={`nav-item ${tab === item.key ? "nav-item--active" : ""}`}
              onClick={() => setTab(item.key)}
            >
              {item.icon}
              <span>{item.label}</span>
            </button>
          ))}
        </nav>

        <div className="sidebar-footer">
          <div className="sidebar-user">
            <span className="avatar">{initials(auth.name)}</span>
            <div>
              <div className="sidebar-user-name">{auth.name}</div>
              <div className="sidebar-user-role">{auth.role}</div>
            </div>
          </div>
          <button type="button" className="logout-btn" onClick={handleLogout}>
            Sign out
          </button>
        </div>
      </aside>

      <div className="workspace">
        <header className="topbar">
          <div>
            <h1>{meta.title}</h1>
            <p className="topbar-sub">{meta.sub}</p>
          </div>
          <span className="status-pill">
            <span className="status-dot" />
            Notion Sync Active
          </span>
        </header>

        <main className="workspace-body">
          {tab === "chat" && <Chat userName={auth.name} isNewJoiner={auth.is_new_joiner} />}
          {tab === "tickets" && <Tickets />}
          {tab === "onboarding" && auth.is_new_joiner && (
            <Onboarding
              onCompleted={() => {
                const updated = { ...auth, is_new_joiner: false };
                setStoredAuth(updated);
                setAuth(updated);
                setTab("chat");
              }}
            />
          )}
          {tab === "employees" && auth.role === "admin" && <Employees />}
          {tab === "admin" && auth.role === "admin" && <Admin />}
        </main>
      </div>
    </div>
  );
}

export default App;
