import { useState, useEffect, useCallback } from "react";
import { api } from "../api";

export default function Employees() {
  const [employees, setEmployees] = useState([]);
  const [departments, setDepartments] = useState([]);
  const [search, setSearch] = useState("");
  const [department, setDepartment] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [notice, setNotice] = useState(null);

  const [showAdd, setShowAdd] = useState(false);
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [dept, setDept] = useState("Engineering");
  const [role, setRole] = useState("");
  const [manager, setManager] = useState("Priya Sharma");

  const loadDepartments = useCallback(() => {
    api.listDepartments().then(setDepartments).catch((err) => setError(err.message));
  }, []);

  useEffect(() => {
    loadDepartments();
  }, [loadDepartments]);

  const loadEmployees = useCallback(() => {
    setLoading(true);
    api
      .listEmployees({ q: search.trim(), department, limit: 200 })
      .then((rows) => {
        setEmployees(rows);
        setError(null);
      })
      .catch((err) => setError(err.message))
      .finally(() => setLoading(false));
  }, [search, department]);

  useEffect(() => {
    const timer = setTimeout(loadEmployees, 250);
    return () => clearTimeout(timer);
  }, [loadEmployees]);

  async function handleCreate(e) {
    e.preventDefault();
    setError(null);
    setNotice(null);
    try {
      const res = await api.createEmployee({ name, email, department: dept, role, manager });
      setNotice(`Added ${res.name} (${res.id}) with ${res.onboarding_tasks_created} onboarding tasks.`);
      setName("");
      setEmail("");
      setRole("");
      setShowAdd(false);
      loadEmployees();
      loadDepartments();
    } catch (err) {
      setError(err.message);
    }
  }

  return (
    <div className="panel">
      <div className="panel-controls">
        <input placeholder="Search name, email or role…" value={search} onChange={(e) => setSearch(e.target.value)} />
        <select value={department} onChange={(e) => setDepartment(e.target.value)}>
          <option value="">All departments</option>
          {departments.map((d) => (
            <option key={d.department} value={d.department}>
              {d.department} ({d.employee_count})
            </option>
          ))}
        </select>
        <button type="button" className="export-link" onClick={() => setShowAdd(!showAdd)}>
          {showAdd ? "Cancel" : "+ Add New Joiner"}
        </button>
      </div>

      {showAdd && (
        <form className="inline-form-card" onSubmit={handleCreate}>
          <input placeholder="Full name" value={name} onChange={(e) => setName(e.target.value)} required />
          <input type="email" placeholder="Work email" value={email} onChange={(e) => setEmail(e.target.value)} required />
          <input placeholder="Department (e.g. Engineering)" value={dept} onChange={(e) => setDept(e.target.value)} required />
          <input placeholder="Role (e.g. SWE I)" value={role} onChange={(e) => setRole(e.target.value)} required />
          <input placeholder="Manager" value={manager} onChange={(e) => setManager(e.target.value)} required />
          <button type="submit">Create &amp; Start Onboarding</button>
        </form>
      )}

      {notice && <div className="notice-banner">{notice}</div>}
      {error && <div className="chat-error">{error}</div>}

      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>ID</th>
              <th>Name</th>
              <th>Role</th>
              <th>Department</th>
              <th>Manager</th>
              <th>Email</th>
            </tr>
          </thead>
          <tbody>
            {employees.map((e) => (
              <tr key={e.id}>
                <td className="ticket-id">{e.id}</td>
                <td>{e.name}</td>
                <td>{e.role}</td>
                <td><span className="badge">{e.department}</span></td>
                <td>{e.manager}</td>
                <td>{e.email}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {!loading && employees.length === 0 && <p className="chat-empty table-empty">No employees found.</p>}
      </div>
    </div>
  );
}
