#!/usr/bin/env python3
"""Dry run: log into Gradescope and print what WOULD be synced.

Touches Gradescope only — never writes to Google Calendar — so it's safe to
run repeatedly while setting things up. Reads credentials from the environment
or a local .env file:

    GRADESCOPE_EMAIL, GRADESCOPE_PASSWORD

Usage:
    python test_local.py                 # active-term courses (what syncs)
    python test_local.py --include-inactive
"""

from __future__ import annotations

import os
import pathlib
import sys

from gradescope import GradescopeClient, GradescopeError


def load_dotenv(path: str = ".env") -> None:
    """Minimal .env loader so `python test_local.py` just works locally."""
    p = pathlib.Path(path)
    if not p.exists():
        return
    for line in p.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        os.environ.setdefault(key.strip(), val.strip())


def main() -> int:
    load_dotenv()
    include_inactive = "--include-inactive" in sys.argv

    email = os.environ.get("GRADESCOPE_EMAIL")
    password = os.environ.get("GRADESCOPE_PASSWORD")
    if not email or not password:
        sys.exit(
            "Set GRADESCOPE_EMAIL and GRADESCOPE_PASSWORD (in your shell or a "
            ".env file) before running."
        )

    gs = GradescopeClient()
    print(f"Logging in as {email} …")
    try:
        gs.login(email, password)
    except GradescopeError as e:
        sys.exit(f"\n✗ {e}")
    print("✓ Logged in.\n")

    exclude = os.environ.get("GRADESCOPE_EXCLUDE_COURSES", "").split(",")
    exclude_asg = os.environ.get("GRADESCOPE_EXCLUDE_ASSIGNMENTS", "").split(",")
    courses = gs.get_courses(include_inactive=include_inactive, exclude=exclude)
    if not courses:
        print("No courses found — the page markup may have changed.")
        return 1

    scope = "all terms" if include_inactive else "active terms only"
    print(f"Found {len(courses)} courses ({scope}):\n")

    total = due_count = done_count = nodate = 0
    for course in courses:
        assignments = gs.get_assignments(course["id"], course["name"], exclude=exclude_asg)
        print(f"■ {course['name']}  ({len(assignments)} assignments)")
        for a in sorted(assignments, key=lambda x: (x.due_at is None, x.due_at or _far())):
            total += 1
            if a.submitted:
                mark, done_count = "✅", done_count + 1
            else:
                mark, due_count = "⬜", due_count + 1
            if a.due_at:
                when = a.due_at.strftime("%a %b %d, %I:%M %p")
            else:
                when, nodate = "(no due date — skipped)", nodate + 1
            print(f"    {mark} {when:>26}   {a.name}")
        print()

    print(
        f"Summary: {total} assignments — {done_count} submitted, "
        f"{due_count} outstanding, {nodate} without a due date (won't sync).\n"
        "This was a dry run. Nothing was written to Google Calendar."
    )
    return 0


def _far():
    import datetime as dt

    return dt.datetime.max.replace(tzinfo=dt.timezone.utc)


if __name__ == "__main__":
    raise SystemExit(main())
