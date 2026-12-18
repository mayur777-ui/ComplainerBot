import { useState, useRef, useEffect } from "react";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { api } from "../api";

const BASE_SUGGESTIONS = [
  { tag: "HR Policy", text: "How many casual leave days do I get per year?" },
  { tag: "IT Support", text: "My VPN won't connect. What should I try?" },
  { tag: "Grievance", text: "My laptop charger is broken urgently, please open a ticket." },
  { tag: "Policy", text: "What is the employee grievance redressal SLA?" },
];

const SLOW_NOTICE_MS = 8000;

function SendIcon() {
  return (
    <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <line x1="22" y1="2" x2="11" y2="13" />
      <polygon points="22 2 15 22 11 13 2 9 22 2" />
    </svg>
  );
}

function initials(name) {
  return (name || "U")
    .split(" ")
    .filter(Boolean)
    .slice(0, 2)
    .map((p) => p[0].toUpperCase())
    .join("");
}

export default function Chat({ userName, isNewJoiner }) {
  const suggestions = isNewJoiner
    ? [{ tag: "Onboarding", text: "Show my onboarding checklist" }, ...BASE_SUGGESTIONS.slice(0, 3)]
    : BASE_SUGGESTIONS;
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [slow, setSlow] = useState(false);
  const [error, setError] = useState(null);
  const sessionId = useRef(crypto.randomUUID());
  const bottomRef = useRef(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, loading]);

  async function send(question) {
    if (!question || loading) return;
    setMessages((m) => [...m, { role: "human", content: question }]);
    setInput("");
    setLoading(true);
    setError(null);
    const slowTimer = setTimeout(() => setSlow(true), SLOW_NOTICE_MS);
    try {
      const res = await api.ask(question, sessionId.current);
      sessionId.current = res.session_id;
      setMessages((m) => [
        ...m,
        { role: "assistant", content: res.answer, actionTaken: res.action_taken, sources: res.sources },
      ]);
    } catch (err) {
      setError(err.message);
    } finally {
      clearTimeout(slowTimer);
      setSlow(false);
      setLoading(false);
    }
  }

  function handleSubmit(e) {
    e.preventDefault();
    send(input.trim());
  }

  function newChat() {
    sessionId.current = crypto.randomUUID();
    setMessages([]);
    setError(null);
  }

  const userInitials = initials(userName);

  return (
    <div className="chat">
      <div className="chat-toolbar">
        <span className="chat-toolbar-title">Complainer AI Agent</span>
        <button type="button" className="link-button" onClick={newChat} disabled={loading || messages.length === 0}>
          New conversation
        </button>
      </div>
      <div className="chat-messages">
        {messages.length === 0 && (
          <div className="chat-welcome">
            <h3>What can we help you resolve today?</h3>
            <p className="chat-empty">Ask about company policies, file a grievance or IT ticket, or track your onboarding.</p>
            <div className="suggestions-grid">
              {suggestions.map((s) => (
                <button key={s.text} type="button" className="suggestion-card" onClick={() => send(s.text)}>
                  <span className="suggestion-tag">{s.tag}</span>
                  <span>{s.text}</span>
                </button>
              ))}
            </div>
          </div>
        )}
        {messages.map((m, i) => (
          <div key={i} className={`msg-row msg-row--${m.role}`}>
            <span className={`msg-avatar msg-avatar--${m.role}`}>
              {m.role === "assistant" ? "AI" : userInitials}
            </span>
            <div className={`chat-bubble chat-bubble--${m.role}`}>
              <div className="chat-bubble-content">
                {m.role === "assistant" ? <Markdown remarkPlugins={[remarkGfm]}>{m.content}</Markdown> : m.content}
              </div>
              {(m.actionTaken || m.sources?.length > 0) && (
                <div className="chat-bubble-meta">
                  {m.actionTaken && <span className="meta-chip">tool: {m.actionTaken}</span>}
                  {m.sources?.length > 0 && <span className="meta-chip">sources: {m.sources.join(", ")}</span>}
                </div>
              )}
            </div>
          </div>
        ))}
        {loading && (
          <div className="msg-row msg-row--assistant">
            <span className="msg-avatar msg-avatar--assistant">AI</span>
            <div className="chat-bubble chat-bubble--assistant chat-bubble--loading">
              {slow ? "Still working on that, please wait…" : "Thinking…"}
            </div>
          </div>
        )}
        <div ref={bottomRef} />
      </div>
      {error && <div className="chat-error">{error}</div>}
      <form className="chat-input" onSubmit={handleSubmit}>
        <input
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Describe a grievance, ask a policy question, or check onboarding…"
          maxLength={2000}
          disabled={loading}
        />
        <button type="submit" disabled={loading || !input.trim()}>
          <SendIcon />
          <span>Send</span>
        </button>
      </form>
    </div>
  );
}
