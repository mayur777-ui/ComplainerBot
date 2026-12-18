"""Lightweight Notion REST API sync for Complainer grievance/support cases."""
import logging
import os
from typing import Optional

import requests

logger = logging.getLogger("nexus.notion")
NOTION_API = "https://api.notion.com/v1"
NOTION_VERSION = "2022-06-28"


def _headers() -> dict:
    return {
        "Authorization": f"Bearer {os.getenv('NOTION_TOKEN', '')}",
        "Notion-Version": NOTION_VERSION,
        "Content-Type": "application/json",
    }


def is_configured() -> bool:
    return bool(os.getenv("NOTION_TOKEN") and os.getenv("NOTION_DATABASE_ID"))


def create_case(ticket: dict, employee_label: str = "") -> Optional[dict]:
    """Create a row in the Notion Grievance Cases database. Returns {'id': ..., 'url': ...} or None."""
    if not is_configured():
        return None
    db_id = os.getenv("NOTION_DATABASE_ID")
    payload = {
        "parent": {"database_id": db_id},
        "properties": {
            "Title": {"title": [{"text": {"content": str(ticket.get("title", "Untitled"))[:200]}}]},
            "Ticket ID": {"rich_text": [{"text": {"content": str(ticket.get("ticket_id") or ticket.get("id", ""))}}]},
            "Employee": {"rich_text": [{"text": {"content": employee_label or str(ticket.get("employee_id") or "Unknown")}}]},
            "Department": {"select": {"name": str(ticket.get("department") or "IT")}},
            "Priority": {"select": {"name": str(ticket.get("priority") or "medium")}},
            "Status": {"select": {"name": str(ticket.get("status") or "open")}},
            "Created At": {"date": {"start": str(ticket.get("created_at", ""))[:10]}},
        },
        "children": [
            {
                "object": "block",
                "type": "paragraph",
                "paragraph": {
                    "rich_text": [{"type": "text", "text": {"content": str(ticket.get("description", ""))[:1900]}}]
                },
            }
        ],
    }
    try:
        resp = requests.post(f"{NOTION_API}/pages", headers=_headers(), json=payload, timeout=10)
        resp.raise_for_status()
        data = resp.json()
        return {"id": data["id"], "url": data.get("url")}
    except Exception as e:
        logger.warning(f"Notion create_case failed: {e}")
        return None


def update_case(notion_page_id: Optional[str], status: Optional[str] = None, priority: Optional[str] = None) -> bool:
    """Sync ticket status and/or priority to an existing Notion page."""
    if not notion_page_id or not is_configured():
        return False
    props = {}
    if status:
        props["Status"] = {"select": {"name": status}}
    if priority:
        props["Priority"] = {"select": {"name": priority}}
    if not props:
        return False
    try:
        resp = requests.patch(
            f"{NOTION_API}/pages/{notion_page_id}",
            headers=_headers(),
            json={"properties": props},
            timeout=10,
        )
        resp.raise_for_status()
        return True
    except Exception as e:
        logger.warning(f"Notion update_case failed for {notion_page_id}: {e}")
        return False


def add_case_comment(notion_page_id: Optional[str], author: str, comment: str) -> bool:
    """Post a ticket comment onto the linked Notion page."""
    if not notion_page_id or not is_configured():
        return False
    payload = {
        "parent": {"page_id": notion_page_id},
        "rich_text": [{"type": "text", "text": {"content": f"{author}: {comment}"[:1900]}}],
    }
    try:
        resp = requests.post(f"{NOTION_API}/comments", headers=_headers(), json=payload, timeout=10)
        resp.raise_for_status()
        return True
    except Exception as e:
        logger.warning(f"Notion add_case_comment failed for {notion_page_id}: {e}")
        return False
