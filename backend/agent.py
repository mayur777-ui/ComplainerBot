import re
from langchain.agents import create_agent
from langchain_core.messages import BaseMessage, HumanMessage, AIMessage, ToolMessage

from tools import (
    create_ticket,
    get_employee,
    generate_report,
    get_stats,
    list_open_tickets,
    get_org_chart,
    apply_leave,
    list_departments,
    summarize_meeting,
    get_digest,
    get_onboarding_checklist,
    complete_onboarding_task,
    grant_onboarding_access,
    create_employee_user,
    set_current_user,
    reset_current_user,
)
from rag import rag_search
from metrics import record_agent_call, record_tool_call
from llm import get_llm

SYSTEM_PROMPT = """You are Complainer, an employee grievance, workplace support, and onboarding AI assistant. You help employees with:
- Grievances & IT/HR support: raising tickets, tracking open tickets, common troubleshooting
- New employee onboarding: Day-1 checklists, viewing/completing onboarding tasks, setup guides
- HR queries: leave policy, reimbursements, benefits, applying leave
- Personal daily digests (leave balance, pending requests, company ticket load)
- Summarizing meeting transcripts into decisions and action items

Rules:
- Use the available tools to fetch real data or take actions — do not guess.
- If a request is ambiguous (e.g. "create a ticket" with no details), ask ONE clarifying question.
- create_ticket checks the knowledge base first and may return a suggested self-serve answer instead
  of opening a ticket — surface that answer to the user, and only call create_ticket with
  force_create=True if they say it didn't help.
- If a tool says an employee name matches more than one person, ask the user which one they mean.
  Never guess between employees.
- Before calling apply_leave, confirm the employee and number of days if not explicitly clear.
  Requests over a few days become pending and need manager approval — say so.
- For HR/Admin requests to create a new employee user, ensure name, email, department, and role are provided (ask if missing), then call create_employee_user.
- create_employee_user does NOT send any email or generate a password. Never claim a welcome email or password was sent; tell HR to share the work email and default employee password manually and advise the new user to change their password after logging in.
- If no tool is relevant, answer from your knowledge and be honest about uncertainty.
- Be concise and professional."""

_agent = None


def _text(content) -> str:
    """Message content can be a string or a list of content blocks depending on the model."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(b if isinstance(b, str) else b.get("text", "") for b in content if isinstance(b, (str, dict)))
    return str(content or "")


def get_agent():
    global _agent
    if _agent is not None:
        return _agent
    _agent = create_agent(
        get_llm(0),
        tools=[
            create_ticket,
            get_employee,
            generate_report,
            rag_search,
            get_stats,
            list_open_tickets,
            get_org_chart,
            apply_leave,
            list_departments,
            summarize_meeting,
            get_digest,
            get_onboarding_checklist,
            complete_onboarding_task,
            grant_onboarding_access,
            create_employee_user,
        ],
        system_prompt=SYSTEM_PROMPT,
    )
    return _agent


def run_agent(question: str, chat_history: list[BaseMessage], user: dict | None = None) -> dict:
    record_agent_call()
    agent = get_agent()
    prompt = question
    if user and user.get("employee_id"):
        nj = "yes (new joiner — guide step-by-step)" if user.get("is_new_joiner") else "no"
        prompt = f"[Logged-in user: {user.get('name')} ({user.get('employee_id')}), role={user.get('role')}, new_joiner={nj}]\n{question}"
    elif user:
        prompt = f"[Logged-in user: {user.get('name')}, role={user.get('role')}]\n{question}"
    messages = chat_history + [HumanMessage(content=prompt)]
    tok = set_current_user(user)
    try:
        result = agent.invoke({"messages": messages})
    finally:
        reset_current_user(tok)

    all_messages: list[BaseMessage] = result["messages"]
    for msg in all_messages:
        if isinstance(msg, ToolMessage):
            record_tool_call(getattr(msg, "name", "unknown"))

    # last AIMessage with non-empty content is the final answer
    final_answer = ""
    for msg in reversed(all_messages):
        if isinstance(msg, AIMessage) and _text(msg.content):
            final_answer = _text(msg.content)
            break

    # find the last tool call name + result
    action_taken = None
    action_result = None
    for msg in reversed(all_messages):
        if isinstance(msg, ToolMessage):
            action_taken = getattr(msg, "name", None)
            action_result = _text(msg.content)
            break

    sources = None
    if action_taken == "rag_search" and isinstance(action_result, str):
        # rag_search formats each hit as "[source]: text"; only match that prefix, not brackets inside the text
        found = re.findall(r"^\[([^\]]+)\]:", action_result, flags=re.MULTILINE)
        sources = list(dict.fromkeys(found)) or None

    return {
        "answer": final_answer,
        "action_taken": action_taken,
        "action_result": action_result,
        "sources": sources,
    }
