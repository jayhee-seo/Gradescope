"""Upsert Gradescope assignments into Google Calendar.

Idempotency trick: we never keep a local database of which assignment maps
to which event. Instead each event carries a private extended property
`gradescope_id=<gid>`. On every run we look the event up by that property,
so re-running (or overlapping cron runs) never creates duplicates.
"""

from __future__ import annotations

import datetime as dt

from google.oauth2 import service_account
from googleapiclient.discovery import build

from gradescope import Assignment

SCOPES = ["https://www.googleapis.com/auth/calendar"]

# Google Calendar colorIds: 11 = tomato (red), 10 = basil (green).
COLOR_TODO = "11"
COLOR_DONE = "10"


def make_service(service_account_info: dict):
    creds = service_account.Credentials.from_service_account_info(
        service_account_info, scopes=SCOPES
    )
    return build("calendar", "v3", credentials=creds, cache_discovery=False)


def _title(a: Assignment) -> str:
    mark = "✅" if a.submitted else "⬜"
    state = "Submitted" if a.submitted else "Due"
    return f"{mark} {a.name} — {a.course_name} ({state})"


def _event_body(a: Assignment) -> dict:
    end = a.due_at
    start = end - dt.timedelta(minutes=30)
    desc = f"Gradescope assignment.\n{a.url}"
    if a.late_due_at:
        desc += f"\n\nLate due date: {a.late_due_at.strftime('%b %d at %I:%M %p')}"
    return {
        "summary": _title(a),
        "description": desc,
        "start": {"dateTime": start.isoformat()},
        "end": {"dateTime": end.isoformat()},
        "colorId": COLOR_DONE if a.submitted else COLOR_TODO,
        "source": {"title": "Gradescope", "url": a.url},
        "extendedProperties": {
            "private": {
                "gradescope_id": a.gid,
                "submitted": "1" if a.submitted else "0",
            }
        },
        "reminders": {
            "useDefault": False,
            "overrides": [
                {"method": "popup", "minutes": 24 * 60},
                {"method": "popup", "minutes": 60},
            ],
        },
    }


def _find_event(service, calendar_id: str, gid: str) -> dict | None:
    resp = (
        service.events()
        .list(
            calendarId=calendar_id,
            privateExtendedProperty=f"gradescope_id={gid}",
            showDeleted=False,
            singleEvents=True,
            maxResults=1,
        )
        .execute()
    )
    items = resp.get("items", [])
    return items[0] if items else None


def upsert(service, calendar_id: str, a: Assignment) -> str:
    """Create or update the event for `a`. Returns 'created'/'updated'/'skipped'."""
    if a.due_at is None:
        return "skipped"  # nothing to schedule without a deadline

    existing = _find_event(service, calendar_id, a.gid)
    body = _event_body(a)

    if existing is None:
        service.events().insert(calendarId=calendar_id, body=body).execute()
        return "created"

    # Only patch when something the user cares about actually changed, to
    # avoid pointless API writes and calendar "updated" notifications.
    changed = (
        existing.get("summary") != body["summary"]
        or existing.get("colorId") != body["colorId"]
        or existing.get("start", {}).get("dateTime", "")[:19]
        != body["start"]["dateTime"][:19]
        or existing.get("end", {}).get("dateTime", "")[:19]
        != body["end"]["dateTime"][:19]
    )
    if not changed:
        return "skipped"

    service.events().patch(
        calendarId=calendar_id, eventId=existing["id"], body=body
    ).execute()
    return "updated"
