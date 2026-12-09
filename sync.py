#!/usr/bin/env python3
"""Entry point: scrape Gradescope, upsert into Google Calendar.

Reads config from environment variables:
  GRADESCOPE_EMAIL
  GRADESCOPE_PASSWORD
  GOOGLE_SERVICE_ACCOUNT_JSON   (the full service-account key file, as JSON)
  CALENDAR_ID                   (target calendar's id)
"""

from __future__ import annotations

import json
import os
import sys

from calendar_sync import make_service, upsert
from gradescope import GradescopeClient, GradescopeError


def _require(name: str) -> str:
    val = os.environ.get(name)
    if not val:
        sys.exit(f"Missing required environment variable: {name}")
    return val


def main() -> int:
    email = _require("GRADESCOPE_EMAIL")
    password = _require("GRADESCOPE_PASSWORD")
    calendar_id = _require("CALENDAR_ID")
    sa_info = json.loads(_require("GOOGLE_SERVICE_ACCOUNT_JSON"))

    gs = GradescopeClient()
    try:
        gs.login(email, password)
    except GradescopeError as e:
        sys.exit(str(e))

    service = make_service(sa_info)

    # Comma-separated course names/ids to skip.
    exclude = os.environ.get("GRADESCOPE_EXCLUDE_COURSES", "").split(",")
    # Comma-separated assignment-name substrings to skip.
    exclude_asg = os.environ.get("GRADESCOPE_EXCLUDE_ASSIGNMENTS", "").split(",")
    courses = gs.get_courses(exclude=exclude)
    if not courses:
        print("No courses found. (Selectors may need updating for your account.)")
        return 0

    stats = {"created": 0, "updated": 0, "skipped": 0}
    total = 0
    for course in courses:
        assignments = gs.get_assignments(course["id"], course["name"], exclude=exclude_asg)
        for a in assignments:
            total += 1
            result = upsert(service, calendar_id, a)
            stats[result] += 1
            flag = "✓" if a.submitted else " "
            print(f"[{flag}] {result:8} {a.course_name}: {a.name}")

    print(
        f"\nDone. {total} assignments across {len(courses)} courses "
        f"— created {stats['created']}, updated {stats['updated']}, "
        f"unchanged {stats['skipped']}."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
