const BASE_URL = import.meta.env.VITE_API_URL || "http://localhost:8000";
const STORAGE_KEY = "nexus_auth";

export function getStoredAuth() {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

export function setStoredAuth(auth) {
  if (auth) localStorage.setItem(STORAGE_KEY, JSON.stringify(auth));
  else localStorage.removeItem(STORAGE_KEY);
}

function authHeaders(extra = {}) {
  const auth = getStoredAuth();
  return auth?.token ? { ...extra, Authorization: `Bearer ${auth.token}` } : extra;
}

function errorMessage(res, data) {
  if (res.status === 401) return data?.detail?.error || data?.error || "Session expired. Please log in again.";
  if (res.status === 403) return data?.detail?.error || "Admin access required.";
  if (res.status === 429) return data?.detail?.error || "Too many requests. Please wait a moment.";
  return data?.detail?.error || data?.error || `Request failed (${res.status})`;
}

async function request(path, options = {}) {
  const headers = authHeaders({ "Content-Type": "application/json", ...options.headers });
  let res;
  try {
    res = await fetch(`${BASE_URL}${path}`, { ...options, headers });
  } catch {
    throw new Error("Can't reach the server. It may be starting up; try again in a minute.");
  }
  const data = await res.json().catch(() => null);
  if (!res.ok) throw new Error(errorMessage(res, data));
  return data;
}

function query(params) {
  const clean = Object.fromEntries(Object.entries(params).filter(([, v]) => v !== "" && v != null));
  const qs = new URLSearchParams(clean).toString();
  return qs ? `?${qs}` : "";
}

export const api = {
  login: (email, password) =>
    request("/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }),
  ask: (question, sessionId) =>
    request("/ask", {
      method: "POST",
      body: JSON.stringify({ question, session_id: sessionId }),
    }),
  listTickets: (params = {}) => request(`/tickets${query(params)}`),
  updateTicketStatus: (id, status) =>
    request(`/tickets/${id}`, {
      method: "PATCH",
      body: JSON.stringify({ status }),
    }),
  deleteTicket: (id) => request(`/tickets/${id}`, { method: "DELETE" }),
  escalateSla: () => request("/tickets/sla-breaches/escalate", { method: "POST" }),
  exportTicketsCsv: async () => {
    const res = await fetch(`${BASE_URL}/tickets/export`, { headers: authHeaders() });
    if (!res.ok) throw new Error(errorMessage(res, null));
    return res.blob();
  },
  getTicketComments: (id) => request(`/tickets/${id}/comments`),
  getTicketHistory: (id) => request(`/tickets/${id}/history`),
  addTicketComment: (id, author, comment) =>
    request(`/tickets/${id}/comments`, {
      method: "POST",
      body: JSON.stringify({ author, comment }),
    }),
  listEmployees: (params = {}) => request(`/employees${query(params)}`),
  createEmployee: (payload) =>
    request("/employees", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  listDepartments: () => request("/departments"),
  getOnboarding: (employeeId) => request(`/onboarding${query({ employee_id: employeeId })}`),
  updateOnboardingTask: (id, status) =>
    request(`/onboarding/${id}`, {
      method: "PATCH",
      body: JSON.stringify({ status }),
    }),
  listLeaveRequests: (status = "pending") => request(`/leave-requests${query({ status })}`),
  decideLeave: (id, action) => request(`/leave-requests/${id}/${action}`, { method: "POST" }),
};
