#!/usr/bin/env python3
"""Setup check, run by the setup page through .github/workflows/check.yml.

Logs into Gradescope, lists active courses, and writes+deletes a test calendar
event. Reports one JSON line as a GitHub annotation titled `gradescope-check`,
which the setup page reads back through the check-run annotations API.
"""

from __future__ import annotations

import datetime as dt
import json
import os

from calendar_sync import make_service
from gradescope import GradescopeClient


def run() -> dict:
    result: dict = {"courses": [], "gradescope_error": None, "calendar_error": None}

    try:
        gs = GradescopeClient()
        gs.login(os.environ["GRADESCOPE_EMAIL"], os.environ["GRADESCOPE_PASSWORD"])
        result["courses"] = gs.get_courses()
    except Exception as e:  # noqa: BLE001 - report any failure to the page
        result["gradescope_error"] = str(e) or type(e).__name__

    try:
        service = make_service(json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"]))
        now = dt.datetime.now(dt.timezone.utc)
        ev = service.events().insert(
            calendarId=os.environ["CALENDAR_ID"],
            body={
                "summary": "Gradescope sync — setup test (safe to ignore)",
                "start": {"dateTime": now.isoformat()},
                "end": {"dateTime": (now + dt.timedelta(minutes=1)).isoformat()},
            },
        ).execute()
        service.events().delete(calendarId=os.environ["CALENDAR_ID"], eventId=ev["id"]).execute()
    except Exception as e:  # noqa: BLE001
        result["calendar_error"] = str(e) or type(e).__name__

    return result


def annotation(result: dict) -> str:
    # Workflow-command escaping, so the JSON survives as one annotation message.
    msg = json.dumps(result).replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
    return f"::notice title=gradescope-check::{msg}"


if __name__ == "__main__":
    assert annotation({"a": "50%\n"}) == '::notice title=gradescope-check::{"a": "50%25\\n"}'
    print(annotation(run()))
