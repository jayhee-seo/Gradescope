#!/usr/bin/env python3
"""Verify Google Calendar access: insert a throwaway event, then delete it.

Confirms that (a) the service-account JSON is valid and (b) the calendar is
shared with it with write permission. Reads:

    GOOGLE_SERVICE_ACCOUNT_JSON   (JSON string of the key file)
    CALENDAR_ID
"""

from __future__ import annotations

import datetime as dt
import json
import os
import sys

from calendar_sync import make_service


def main() -> int:
    raw = os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON")
    calendar_id = os.environ.get("CALENDAR_ID")
    if not raw or not calendar_id:
        sys.exit("Set GOOGLE_SERVICE_ACCOUNT_JSON and CALENDAR_ID first.")

    try:
        info = json.loads(raw)
    except json.JSONDecodeError as e:
        sys.exit(f"GOOGLE_SERVICE_ACCOUNT_JSON is not valid JSON: {e}")

    client_email = info.get("client_email", "(unknown)")
    print(f"Service account: {client_email}")
    print(f"Calendar ID:     {calendar_id}")

    service = make_service(info)
    now = dt.datetime.now(dt.timezone.utc)
    body = {
        "summary": "Gradescope sync — connectivity test (safe to ignore)",
        "start": {"dateTime": now.isoformat()},
        "end": {"dateTime": (now + dt.timedelta(minutes=1)).isoformat()},
    }
    try:
        ev = service.events().insert(calendarId=calendar_id, body=body).execute()
        service.events().delete(calendarId=calendar_id, eventId=ev["id"]).execute()
    except Exception as e:  # noqa: BLE001 - surface any API error plainly
        print("\n✗ Could not write to the calendar.")
        print(f"  {type(e).__name__}: {e}")
        print(
            "\nMost common cause: the calendar isn't shared with the service "
            f"account.\nIn Google Calendar → that calendar's Settings → "
            f"'Share with specific people' →\nadd  {client_email}  with "
            "'Make changes to events'."
        )
        return 1

    print("\n✓ Success — created and deleted a test event. Calendar is ready.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
