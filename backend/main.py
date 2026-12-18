import os
import io
import csv
import json
import hmac
import base64
import hashlib
import time
import uuid
import logging
import subprocess
from datetime import datetime, timezone
from contextlib import asynccontextmanager
from typing import Optional

from dotenv import load_dotenv
load_dotenv()

from fastapi import FastAPI, HTTPException, Query, Request, Depends, BackgroundTasks
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from langchain_core.messages import HumanMessage, AIMessage

from models import (
    AskRequest, AskResponse, ErrorResponse, TicketStatusUpdate, EmployeeUpdate,
    ReportCreate, TicketCommentCreate, MeetingTranscript, RagDocumentCreate, LoginRequest,
    EmployeeCreate, OnboardingTaskUpdate,
)
from agent import run_agent
from memory import load_history, save_history, clear_history, ping as memory_ping
from db import execute, rows_to_dicts, ping as db_ping, migrate as db_migrate
from rag import search_with_scores, list_sources, add_document, delete_by_source, ping as rag_ping
from metrics import record_request, render_prometheus, get_roi_stats, load_persisted as load_persisted_metrics
from tools import (
    log_ticket_event, decide_leave_request,
    summarize_meeting, get_digest,
    create_onboarding_for_employee,
    create_employee_record,
    is_employee_new_joiner,
    sync_onboarding_completion,
    _hours_since, SLA_HOURS, report_period_key,
)
from integrations import handle_slack_event, should_process_slack_event
from ratelimit import limit_llm_calls
from scheduler import start_scheduler, stop_scheduler, run_daily_digest, run_sla_sweep
import notion_sync

SLACK_SIGNING_SECRET = os.getenv("SLACK_SIGNING_SECRET")

VALID_TICKET_STATUSES = {"open", "in_progress", "closed"}

logger = logging.getLogger("nexus")
logging.basicConfig(level=logging.INFO)

# ── Auth ─────────────────────────────────────────────────────────────────────
# Login-based Bearer token auth (specific admin login -> role "admin", employee login -> role "user").
# Optional X-API-Key fallback is kept for automated cron/API callers when NEXUS_API_KEY / NEXUS_ADMIN_API_KEY are set.
AUTH_SECRET = os.getenv("AUTH_SECRET") or "nexus-dev-secret-change-in-prod"
ADMIN_EMAIL = os.getenv("ADMIN_EMAIL", "admin@nexus.io")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "admin123")
USER_PASSWORD = os.getenv("USER_PASSWORD", "user123")
TOKEN_TTL_SECONDS = 86400

API_KEY = os.getenv("NEXUS_API_KEY") or None
ADMIN_API_KEY = os.getenv("NEXUS_ADMIN_API_KEY") or None
AUTH_DISABLED = os.getenv("NEXUS_AUTH_DISABLED", "false").lower() == "true"
# /slack/events authenticates with Slack's request signature instead of Bearer/API key.
PUBLIC_PATHS = {"/auth/login", "/health", "/docs", "/openapi.json", "/redoc", "/slack/events"}


def _check_auth_config():
    if AUTH_DISABLED:
        logger.warning("NEXUS_AUTH_DISABLED=true: every route is open. Never use this on a public deployment.")


def _b64_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _b64_decode(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _create_token(payload: dict) -> str:
    body = {**payload, "exp": int(time.time()) + TOKEN_TTL_SECONDS}
    encoded = _b64_encode(json.dumps(body, separators=(",", ":")).encode())
    sig = hmac.new(AUTH_SECRET.encode(), encoded.encode(), hashlib.sha256).hexdigest()
    return f"{encoded}.{sig}"


def _verify_token(token: str) -> Optional[dict]:
    try:
        encoded, sig = token.split(".", 1)
        expected = hmac.new(AUTH_SECRET.encode(), encoded.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected):
            return None
        data = json.loads(_b64_decode(encoded))
        if data.get("exp", 0) < time.time():
            return None
        return data
    except Exception:
        return None


def _key_matches(supplied: str, expected: Optional[str]) -> bool:
    return bool(expected) and hmac.compare_digest(supplied.encode(), expected.encode())


def _resolve_request_user(request: Request) -> Optional[dict]:
    auth = request.headers.get("Authorization", "")
    if auth.startswith("Bearer "):
        user = _verify_token(auth[7:].strip())
        if user:
            return user
    api_key = request.headers.get("X-API-Key", "")
    if _key_matches(api_key, ADMIN_API_KEY):
        return {"role": "admin", "name": "Admin", "email": ADMIN_EMAIL, "employee_id": None}
    if _key_matches(api_key, API_KEY):
        return {"role": "user", "name": "API User", "email": "", "employee_id": None}
    return None


def _is_admin(request: Request) -> bool:
    if AUTH_DISABLED:
        return True
    user = getattr(request.state, "user", None) or _resolve_request_user(request)
    return bool(user and user.get("role") == "admin")


def _is_user(request: Request) -> bool:
    if AUTH_DISABLED:
        return True
    user = getattr(request.state, "user", None) or _resolve_request_user(request)
    return user is not None


def require_admin(request: Request):
    if not _is_admin(request):
        raise HTTPException(status_code=403, detail={"error": "Admin access required", "code": "FORBIDDEN"})


ADMIN = [Depends(require_admin)]


def _git_commit() -> str:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"], stderr=subprocess.DEVNULL
        ).decode().strip()
    except Exception:
        return "unknown"


GIT_COMMIT = _git_commit()


def _to_csv(rows: list) -> str:
    if not rows:
        return ""
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=list(rows[0].keys()))
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue()


def _internal_error(request: Request, status: int, code: str, public_message: str, exc: Exception):
    """Log the real error server-side; return only a generic message plus the request ID to the caller."""
    req_id = getattr(request.state, "request_id", "-")
    logger.exception(f"[{req_id}] {code}: {exc}")
    return HTTPException(status_code=status, detail={"error": public_message, "code": code, "request_id": req_id})


@asynccontextmanager
async def lifespan(app: FastAPI):
    _check_auth_config()
    # warm up agent on startup (loads Groq client + tool schemas)
    from agent import get_agent
    get_agent()
    try:
        db_migrate()
    except Exception as e:
        logger.warning(f"Startup migration skipped: {e}")
    load_persisted_metrics()
    start_scheduler()
    yield
    stop_scheduler()


app = FastAPI(
    title="Nexus — Enterprise AI Assistant",
    description="Ask anything. Act instantly.",
    version="1.1.0",
    lifespan=lifespan,
)


# Middleware order: Starlette runs the LAST-added middleware first. CORS is added last so it wraps
# everything, which means browser preflights are answered before auth and 401s still carry CORS headers.

@app.middleware("http")
async def api_key_auth(request: Request, call_next):
    if request.method != "OPTIONS" and request.url.path not in PUBLIC_PATHS:
        user = _resolve_request_user(request)
        request.state.user = user
        if not AUTH_DISABLED and user is None:
            return JSONResponse(status_code=401, content={"error": "Please log in to continue", "code": "UNAUTHORIZED"})
    return await call_next(request)


@app.middleware("http")
async def request_logging(request: Request, call_next):
    start = time.monotonic()
    response = await call_next(request)
    duration_ms = round((time.monotonic() - start) * 1000, 1)
    req_id = getattr(request.state, "request_id", "-")
    logger.info(f"[{req_id}] {request.method} {request.url.path} {response.status_code} {duration_ms}ms")
    record_request(request.url.path)
    return response


@app.middleware("http")
async def request_id(request: Request, call_next):
    req_id = (request.headers.get("X-Request-ID") or uuid.uuid4().hex[:12])[:64]
    request.state.request_id = req_id
    response = await call_next(request)
    response.headers["X-Request-ID"] = req_id
    return response


app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",") if o.strip()],
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Request-ID"],
)


@app.post("/ask", response_model=AskResponse, dependencies=[Depends(limit_llm_calls)])
async def ask(req: AskRequest, request: Request):
    session_id = req.session_id or str(uuid.uuid4())

    try:
        history = await run_in_threadpool(load_history, session_id)
    except Exception:
        history = []

    user = getattr(request.state, "user", None) or _resolve_request_user(request)
    if user and user.get("employee_id"):
        user = {**user, "is_new_joiner": await run_in_threadpool(is_employee_new_joiner, user["employee_id"])}
    try:
        result = await run_in_threadpool(run_agent, req.question, history, user)
    except Exception as e:
        err = str(e).lower()
        if "rate limit" in err or "429" in err:
            raise HTTPException(status_code=429, detail={"error": "Groq rate limit hit. Retry in a moment.", "code": "RATE_LIMITED"})
        raise _internal_error(request, 500, "AGENT_ERROR", "The assistant failed to answer. Please try again.", e)

    updated_history = history + [
        HumanMessage(content=req.question),
        AIMessage(content=result["answer"]),
    ]
    try:
        await run_in_threadpool(save_history, session_id, updated_history)
    except Exception:
        pass  # memory failure is non-fatal

    return AskResponse(
        answer=result["answer"],
        action_taken=result.get("action_taken"),
        action_result=result.get("action_result"),
        sources=result.get("sources"),
        session_id=session_id,
    )


@app.post("/auth/login")
async def login(body: LoginRequest):
    email = body.email.strip()
    if email.lower() == ADMIN_EMAIL.lower() and hmac.compare_digest(body.password, ADMIN_PASSWORD):
        user = {"role": "admin", "name": "Admin", "email": ADMIN_EMAIL, "employee_id": None, "is_new_joiner": False}
        return {"token": _create_token(user), **user}

    rows = rows_to_dicts(await run_in_threadpool(
        execute, "SELECT id, name, email, COALESCE(is_new_joiner, 0) AS is_new_joiner FROM employees WHERE LOWER(email) = LOWER(?) LIMIT 1", [email]
    ))
    if rows and hmac.compare_digest(body.password, USER_PASSWORD):
        emp = rows[0]
        user = {
            "role": "user",
            "name": emp["name"],
            "email": emp["email"],
            "employee_id": emp["id"],
            "is_new_joiner": bool(emp.get("is_new_joiner")),
        }
        return {"token": _create_token(user), **user}

    raise HTTPException(status_code=401, detail={"error": "Invalid email or password", "code": "INVALID_CREDENTIALS"})


@app.get("/auth/me")
async def me(request: Request):
    user = getattr(request.state, "user", None) or _resolve_request_user(request)
    if not user:
        raise HTTPException(status_code=401, detail={"error": "Not authenticated", "code": "UNAUTHORIZED"})
    if user.get("employee_id"):
        user = {**user, "is_new_joiner": await run_in_threadpool(is_employee_new_joiner, user["employee_id"])}
    return user


@app.get("/health")
async def health():
    return {"status": "ok", "service": "nexus"}


@app.get("/version")
async def version():
    return {"version": app.version, "commit": GIT_COMMIT}


@app.get("/metrics")
async def metrics():
    return Response(content=render_prometheus(), media_type="text/plain; version=0.0.4")


@app.get("/health/deep")
async def health_deep():
    turso, qdrant, redis = await run_in_threadpool(
        lambda: (db_ping(), rag_ping(), memory_ping())
    )
    services = {"turso": turso, "qdrant": qdrant, "redis": redis}
    overall = "ok" if all(s["status"] in ("up", "not_configured") for s in services.values()) else "degraded"
    return {"status": overall, "services": services}


@app.get("/employees", dependencies=ADMIN)
async def list_employees(
    department: Optional[str] = Query(None),
    q: Optional[str] = Query(None),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    where = []
    params = []
    if department:
        where.append("department = ?")
        params.append(department)
    if q:
        where.append("(name LIKE ? OR email LIKE ? OR role LIKE ?)")
        params.extend([f"%{q}%", f"%{q}%", f"%{q}%"])

    sql = "SELECT * FROM employees"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " LIMIT ? OFFSET ?"
    params.extend([limit, offset])

    result = await run_in_threadpool(execute, sql, params)
    return rows_to_dicts(result)


@app.post("/employees", dependencies=ADMIN)
async def create_employee(body: EmployeeCreate):
    emp, err = await run_in_threadpool(
        create_employee_record,
        body.name,
        body.email,
        body.department,
        body.role,
        body.manager,
        body.leave_balance,
    )
    if err:
        raise HTTPException(status_code=400, detail={"error": err, "code": "DUPLICATE_EMAIL"})
    return emp


@app.get("/onboarding")
async def list_onboarding(request: Request, employee_id: Optional[str] = Query(None)):
    is_admin = _is_admin(request)
    target_id = employee_id if (is_admin and employee_id) else _current_employee_id(request)
    if not target_id:
        return []
    if not is_admin and not await run_in_threadpool(is_employee_new_joiner, target_id):
        raise HTTPException(status_code=403, detail={"error": "Onboarding is only enabled for new joiners", "code": "FORBIDDEN"})
    return await run_in_threadpool(create_onboarding_for_employee, target_id)


@app.patch("/onboarding/{task_id}")
async def update_onboarding_task(task_id: str, body: OnboardingTaskUpdate, request: Request):
    if body.status not in ("pending", "done"):
        raise HTTPException(status_code=400, detail={"error": "status must be pending or done", "code": "INVALID_STATUS"})
    rows = rows_to_dicts(await run_in_threadpool(
        execute, "SELECT * FROM onboarding_tasks WHERE id = ?", [task_id]
    ))
    if not rows:
        raise HTTPException(status_code=404, detail={"error": "Onboarding task not found", "code": "NOT_FOUND"})
    task = rows[0]
    is_admin = _is_admin(request)
    if not is_admin and task.get("employee_id") != _current_employee_id(request):
        raise HTTPException(status_code=403, detail={"error": "You can only update your own onboarding tasks", "code": "FORBIDDEN"})
    if not is_admin and not await run_in_threadpool(is_employee_new_joiner, task["employee_id"]):
        raise HTTPException(status_code=403, detail={"error": "Onboarding access is not active for your account", "code": "FORBIDDEN"})
    completed_at = datetime.now(timezone.utc).isoformat() if body.status == "done" else None
    await run_in_threadpool(
        execute, "UPDATE onboarding_tasks SET status = ?, completed_at = ? WHERE id = ?", [body.status, completed_at, task_id]
    )
    all_done = await run_in_threadpool(sync_onboarding_completion, task["employee_id"])
    return {**task, "status": body.status, "completed_at": completed_at, "onboarding_completed": all_done}


@app.get("/departments", dependencies=ADMIN)
async def list_departments():
    result = await run_in_threadpool(
        execute,
        "SELECT department, COUNT(*) as employee_count FROM employees GROUP BY department ORDER BY department",
    )
    return rows_to_dicts(result)


@app.patch("/employees/{employee_id}", dependencies=ADMIN)
async def update_employee(employee_id: str, body: EmployeeUpdate):
    existing = rows_to_dicts(await run_in_threadpool(
        execute, "SELECT * FROM employees WHERE id = ?", [employee_id]
    ))
    if not existing:
        raise HTTPException(status_code=404, detail={"error": f"No employee found with id '{employee_id}'", "code": "NOT_FOUND"})

    updates = body.model_dump(exclude_unset=True)
    if not updates:
        raise HTTPException(status_code=400, detail={"error": "No fields provided to update", "code": "NO_UPDATE_FIELDS"})

    set_clause = ", ".join(f"{field} = ?" for field in updates)
    await run_in_threadpool(
        execute, f"UPDATE employees SET {set_clause} WHERE id = ?", [*updates.values(), employee_id]
    )
    updated = rows_to_dicts(await run_in_threadpool(
        execute, "SELECT * FROM employees WHERE id = ?", [employee_id]
    ))
    return updated[0]


@app.get("/employees/{employee_id}", dependencies=ADMIN)
async def get_employee_endpoint(employee_id: str):
    rows = rows_to_dicts(await run_in_threadpool(
        execute, "SELECT * FROM employees WHERE id = ?", [employee_id]
    ))
    if not rows:
        raise HTTPException(status_code=404, detail={"error": f"No employee found with id '{employee_id}'", "code": "NOT_FOUND"})
    return rows[0]


@app.get("/employees/{employee_id}/reports", dependencies=ADMIN)
async def employee_reports(employee_id: str):
    emp = rows_to_dicts(await run_in_threadpool(
        execute, "SELECT name FROM employees WHERE id = ?", [employee_id]
    ))
    if not emp:
        raise HTTPException(status_code=404, detail={"error": f"No employee found with id '{employee_id}'", "code": "NOT_FOUND"})
    result = await run_in_threadpool(
        execute, "SELECT * FROM employees WHERE manager = ?", [emp[0]["name"]]
    )
    return rows_to_dicts(result)


def _current_employee_id(request: Request) -> Optional[str]:
    user = getattr(request.state, "user", None) or _resolve_request_user(request)
    return user.get("employee_id") if user else None


async def _get_accessible_ticket(request: Request, ticket_id: str) -> dict:
    rows = rows_to_dicts(await run_in_threadpool(
        execute, "SELECT * FROM tickets WHERE id = ?", [ticket_id]
    ))
    if not rows:
        raise HTTPException(status_code=404, detail={"error": f"No ticket found with id '{ticket_id}'", "code": "NOT_FOUND"})
    ticket = rows[0]
    if not _is_admin(request) and ticket.get("employee_id") != _current_employee_id(request):
        raise HTTPException(status_code=403, detail={"error": "You can only access your own tickets", "code": "FORBIDDEN"})
    return ticket


@app.get("/tickets")
async def list_tickets(
    request: Request,
    status: Optional[str] = Query(None),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    where = []
    params = []
    if not _is_admin(request):
        emp_id = _current_employee_id(request)
        if not emp_id:
            return []
        where.append("employee_id = ?")
        params.append(emp_id)
    if status:
        where.append("status = ?")
        params.append(status)
    sql = "SELECT * FROM tickets"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY created_at DESC LIMIT ? OFFSET ?"
    params.extend([limit, offset])
    result = await run_in_threadpool(execute, sql, params)
    return rows_to_dicts(result)


@app.get("/tickets/export")
async def export_tickets(request: Request):
    if _is_admin(request):
        rows = rows_to_dicts(await run_in_threadpool(execute, "SELECT * FROM tickets ORDER BY created_at DESC"))
    else:
        emp_id = _current_employee_id(request)
        rows = rows_to_dicts(await run_in_threadpool(
            execute, "SELECT * FROM tickets WHERE employee_id = ? ORDER BY created_at DESC", [emp_id]
        )) if emp_id else []
    csv_data = _to_csv(rows)
    return Response(content=csv_data, media_type="text/csv", headers={"Content-Disposition": "attachment; filename=tickets.csv"})


@app.get("/tickets/sla-breaches", dependencies=ADMIN)
async def get_sla_breaches():
    rows = rows_to_dicts(await run_in_threadpool(
        execute, "SELECT id, title, priority, created_at FROM tickets WHERE status = 'open' AND priority != 'high'"
    ))
    breaching = [r for r in rows if r.get("created_at") and _hours_since(r["created_at"]) >= SLA_HOURS]
    return {"sla_hours": SLA_HOURS, "breaching": breaching}


@app.post("/tickets/sla-breaches/escalate", dependencies=ADMIN)
async def run_sla_escalation():
    escalated = await run_in_threadpool(run_sla_sweep)
    return {"escalated": escalated}


@app.get("/tickets/{ticket_id}")
async def get_ticket(ticket_id: str, request: Request):
    return await _get_accessible_ticket(request, ticket_id)


@app.patch("/tickets/{ticket_id}")
async def update_ticket(ticket_id: str, body: TicketStatusUpdate, request: Request):
    if body.status not in VALID_TICKET_STATUSES:
        raise HTTPException(status_code=400, detail={"error": f"status must be one of {sorted(VALID_TICKET_STATUSES)}", "code": "INVALID_STATUS"})
    ticket = await _get_accessible_ticket(request, ticket_id)
    await run_in_threadpool(
        execute, "UPDATE tickets SET status = ? WHERE id = ?", [body.status, ticket_id]
    )
    await run_in_threadpool(log_ticket_event, ticket_id, body.status, "status updated via API")
    if ticket.get("notion_page_id"):
        await run_in_threadpool(notion_sync.update_case, ticket["notion_page_id"], body.status)
    updated = rows_to_dicts(await run_in_threadpool(
        execute, "SELECT * FROM tickets WHERE id = ?", [ticket_id]
    ))
    return updated[0]


@app.delete("/tickets/{ticket_id}", dependencies=ADMIN)
async def delete_ticket(ticket_id: str):
    existing = rows_to_dicts(await run_in_threadpool(
        execute, "SELECT id FROM tickets WHERE id = ?", [ticket_id]
    ))
    if not existing:
        raise HTTPException(status_code=404, detail={"error": f"No ticket found with id '{ticket_id}'", "code": "NOT_FOUND"})
    await run_in_threadpool(log_ticket_event, ticket_id, "deleted", "ticket deleted via API")
    await run_in_threadpool(execute, "DELETE FROM tickets WHERE id = ?", [ticket_id])
    return {"status": "deleted", "ticket_id": ticket_id}


@app.get("/tickets/{ticket_id}/history")
async def ticket_history(ticket_id: str, request: Request):
    await _get_accessible_ticket(request, ticket_id)
    events = rows_to_dicts(await run_in_threadpool(
        execute, "SELECT * FROM ticket_events WHERE ticket_id = ? ORDER BY created_at ASC", [ticket_id]
    ))
    return events


@app.post("/tickets/{ticket_id}/comments")
async def add_ticket_comment(ticket_id: str, body: TicketCommentCreate, request: Request):
    ticket = await _get_accessible_ticket(request, ticket_id)
    comment_id = uuid.uuid4().hex
    created_at = datetime.now(timezone.utc).isoformat()
    await run_in_threadpool(
        execute,
        "INSERT INTO ticket_comments (id, ticket_id, author, comment, created_at) VALUES (?, ?, ?, ?, ?)",
        [comment_id, ticket_id, body.author, body.comment, created_at],
    )
    if ticket.get("notion_page_id"):
        await run_in_threadpool(notion_sync.add_case_comment, ticket["notion_page_id"], body.author, body.comment)
    return {"id": comment_id, "ticket_id": ticket_id, "author": body.author, "comment": body.comment, "created_at": created_at}


@app.get("/tickets/{ticket_id}/comments")
async def list_ticket_comments(ticket_id: str, request: Request):
    await _get_accessible_ticket(request, ticket_id)
    comments = rows_to_dicts(await run_in_threadpool(
        execute, "SELECT * FROM ticket_comments WHERE ticket_id = ? ORDER BY created_at ASC", [ticket_id]
    ))
    return comments


@app.post("/reports", dependencies=ADMIN)
async def create_report(body: ReportCreate):
    report_id = f"RPT-{uuid.uuid4().hex[:6].upper()}"
    await run_in_threadpool(
        execute,
        "INSERT INTO reports (id, type, period, summary) VALUES (?, ?, ?, ?)",
        [report_id, body.type.lower(), body.period, body.summary],
    )
    return {"id": report_id, "type": body.type.lower(), "period": body.period, "summary": body.summary}


@app.get("/reports/{report_type}/trend")
async def report_trend(report_type: str):
    rows = rows_to_dicts(await run_in_threadpool(
        execute, "SELECT * FROM reports WHERE type = ?", [report_type.lower()]
    ))
    if not rows:
        raise HTTPException(status_code=404, detail={"error": f"No reports found for type '{report_type}'", "code": "NOT_FOUND"})
    return sorted(rows, key=lambda r: report_period_key(r.get("period")))


@app.get("/reports/{report_type}/export")
async def export_reports(report_type: str):
    rows = rows_to_dicts(await run_in_threadpool(
        execute, "SELECT * FROM reports WHERE type = ?", [report_type.lower()]
    ))
    if not rows:
        raise HTTPException(status_code=404, detail={"error": f"No reports found for type '{report_type}'", "code": "NOT_FOUND"})
    rows.sort(key=lambda r: report_period_key(r.get("period")))
    csv_data = _to_csv(rows)
    return Response(content=csv_data, media_type="text/csv", headers={"Content-Disposition": f"attachment; filename={report_type.lower()}_reports.csv"})


@app.get("/stats")
async def stats():
    employees = rows_to_dicts(await run_in_threadpool(execute, "SELECT id FROM employees"))
    open_tickets = rows_to_dicts(await run_in_threadpool(execute, "SELECT id FROM tickets WHERE status = 'open'"))
    all_tickets = rows_to_dicts(await run_in_threadpool(execute, "SELECT id FROM tickets"))
    return {
        "total_employees": len(employees),
        "open_tickets": len(open_tickets),
        "total_tickets": len(all_tickets),
    }


@app.get("/stats/tickets-by-priority")
async def stats_tickets_by_priority():
    result = await run_in_threadpool(
        execute, "SELECT priority, COUNT(*) as count FROM tickets GROUP BY priority"
    )
    return rows_to_dicts(result)


@app.get("/session/{session_id}/history", dependencies=ADMIN)
async def session_history(session_id: str):
    history = await run_in_threadpool(load_history, session_id)
    return [
        {"role": "human" if isinstance(m, HumanMessage) else "assistant", "content": m.content}
        for m in history
    ]


@app.delete("/session/{session_id}")
async def delete_session(session_id: str):
    await run_in_threadpool(clear_history, session_id)
    return {"status": "cleared", "session_id": session_id}


@app.get("/rag/search", dependencies=ADMIN)
async def rag_search_endpoint(request: Request, q: str = Query(..., min_length=1), k: int = Query(3, ge=1, le=10)):
    try:
        results = await run_in_threadpool(search_with_scores, q, k)
    except Exception as e:
        raise _internal_error(request, 503, "RAG_UNAVAILABLE", "Document search is unavailable", e)
    return {"query": q, "results": results}


@app.get("/rag/sources", dependencies=ADMIN)
async def rag_sources_endpoint(request: Request):
    try:
        sources = await run_in_threadpool(list_sources)
    except Exception as e:
        raise _internal_error(request, 503, "RAG_UNAVAILABLE", "Document search is unavailable", e)
    return {"sources": sources}


@app.post("/rag/documents", dependencies=ADMIN)
async def add_rag_document(body: RagDocumentCreate, request: Request):
    try:
        result = await run_in_threadpool(add_document, body.text, body.source)
    except Exception as e:
        raise _internal_error(request, 503, "RAG_UNAVAILABLE", "Document search is unavailable", e)
    return result


@app.delete("/rag/documents/{source}", dependencies=ADMIN)
async def delete_rag_document(source: str, request: Request):
    try:
        result = await run_in_threadpool(delete_by_source, source)
    except Exception as e:
        raise _internal_error(request, 503, "RAG_UNAVAILABLE", "Document search is unavailable", e)
    return result


# ── Leave approval workflow ─────────────────────────────────────────────────

@app.get("/leave-requests", dependencies=ADMIN)
async def list_leave_requests(status: Optional[str] = Query(None)):
    if status:
        result = await run_in_threadpool(
            execute, "SELECT * FROM leave_requests WHERE status = ? ORDER BY requested_at DESC", [status]
        )
    else:
        result = await run_in_threadpool(execute, "SELECT * FROM leave_requests ORDER BY requested_at DESC")
    return rows_to_dicts(result)


@app.post("/leave-requests/{request_id}/approve", dependencies=ADMIN)
async def approve_leave_request(request_id: str):
    result = await run_in_threadpool(decide_leave_request, request_id, True, "manager")
    if "error" in result:
        raise HTTPException(status_code=400, detail={"error": result["error"], "code": "LEAVE_REQUEST_ERROR"})
    return result


@app.post("/leave-requests/{request_id}/reject", dependencies=ADMIN)
async def reject_leave_request(request_id: str):
    result = await run_in_threadpool(decide_leave_request, request_id, False, "manager")
    if "error" in result:
        raise HTTPException(status_code=400, detail={"error": result["error"], "code": "LEAVE_REQUEST_ERROR"})
    return result


# ── ROI / digest ─────────────────────────────────────────────────────────────

@app.get("/stats/roi")
async def stats_roi():
    return get_roi_stats()


@app.get("/digest/{identifier}")
async def digest_endpoint(identifier: str):
    result = await run_in_threadpool(get_digest.invoke, {"identifier": identifier})
    if isinstance(result, dict) and "error" in result:
        raise HTTPException(status_code=404, detail={"error": result["error"], "code": "NOT_FOUND"})
    return result


# ── Meeting summarizer ────────────────────────────────────────────────

@app.post("/meetings/summarize", dependencies=[Depends(limit_llm_calls)])
async def summarize_meeting_endpoint(body: MeetingTranscript, request: Request):
    result = await run_in_threadpool(summarize_meeting.invoke, {"transcript": body.transcript})
    if isinstance(result, dict) and "error" in result:
        raise _internal_error(request, 502, "SUMMARIZE_ERROR", "Meeting summary failed. Please try again.", RuntimeError(result["error"]))
    return result


# ── Ops triggers (for an external cron when the host sleeps) ────────────────

@app.post("/ops/digest", dependencies=ADMIN)
async def trigger_daily_digest():
    return await run_in_threadpool(run_daily_digest)


# ── Slack integration ────────────────────────────────────────────────────────

def _verify_slack_signature(request: Request, raw_body: bytes) -> bool:
    timestamp = request.headers.get("X-Slack-Request-Timestamp", "")
    signature = request.headers.get("X-Slack-Signature", "")
    if not SLACK_SIGNING_SECRET or not timestamp or not signature:
        return False
    try:
        if abs(time.time() - int(timestamp)) > 60 * 5:
            return False
    except ValueError:
        return False
    basestring = b"v0:" + timestamp.encode() + b":" + raw_body
    computed = "v0=" + hmac.new(SLACK_SIGNING_SECRET.encode(), basestring, hashlib.sha256).hexdigest()
    return hmac.compare_digest(computed, signature)


@app.post("/slack/events")
async def slack_events(request: Request, background_tasks: BackgroundTasks):
    if not SLACK_SIGNING_SECRET:
        # Fail closed: without the signing secret anyone could make the bot act on their behalf.
        return JSONResponse(status_code=503, content={"error": "Slack integration not configured (SLACK_SIGNING_SECRET unset)"})
    raw_body = await request.body()
    if not _verify_slack_signature(request, raw_body):
        return JSONResponse(status_code=401, content={"error": "invalid Slack signature"})
    payload = await request.json()
    if payload.get("type") == "url_verification":
        return {"challenge": payload.get("challenge")}
    # Slack retries any event it doesn't get a 200 for within 3s. Acknowledge right away, run the agent
    # in the background, and skip retries/duplicates so each message gets exactly one reply.
    if request.headers.get("X-Slack-Retry-Num") is None and should_process_slack_event(payload):
        background_tasks.add_task(handle_slack_event, payload)  # sync fn: Starlette runs it in a thread
    return {"ok": True}
