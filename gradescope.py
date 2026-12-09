"""Minimal Gradescope scraper: log in, list courses, list assignments.

Gradescope has no public API, so this logs in as you and parses HTML.
The CSS selectors below match gradescope.com as of 2026; if the site's
markup changes, adjust the selectors in `get_courses` / `get_assignments`.
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import re

import requests
from bs4 import BeautifulSoup
from dateutil import parser as dateparser

BASE = "https://www.gradescope.com"


@dataclasses.dataclass
class Assignment:
    gid: str  # stable Gradescope id, unique per (course, assignment)
    name: str
    course_name: str
    due_at: dt.datetime | None
    submitted: bool
    url: str
    late_due_at: dt.datetime | None = None


class GradescopeError(RuntimeError):
    pass


class GradescopeClient:
    def __init__(self) -> None:
        self.session = requests.Session()
        self.session.headers.update(
            {
                "User-Agent": (
                    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/124.0 Safari/537.36"
                )
            }
        )

    # -- auth ---------------------------------------------------------------
    def login(self, email: str, password: str) -> None:
        # Gradescope uses a Rails CSRF token that must be scraped from the
        # login form before POSTing credentials.
        resp = self.session.get(f"{BASE}/login")
        resp.raise_for_status()
        token = self._csrf_token(resp.text)

        resp = self.session.post(
            f"{BASE}/login",
            data={
                "utf8": "✓",
                "authenticity_token": token,
                "session[email]": email,
                "session[password]": password,
                "session[remember_me]": "1",
                "commit": "Log In",
                "session[remember_me_sso]": "0",
            },
            allow_redirects=True,
        )
        resp.raise_for_status()
        # A successful login redirects to /account; the login page keeps
        # showing the sign-in form.
        if "/login" in resp.url or "session[email]" in resp.text:
            raise GradescopeError(
                "Login failed. Check GRADESCOPE_EMAIL / GRADESCOPE_PASSWORD, "
                "and that the account uses email+password (not school SSO)."
            )

    @staticmethod
    def _csrf_token(html: str) -> str:
        soup = BeautifulSoup(html, "html.parser")
        meta = soup.find("meta", attrs={"name": "csrf-token"})
        if meta and meta.get("content"):
            return meta["content"]
        field = soup.find("input", attrs={"name": "authenticity_token"})
        if field and field.get("value"):
            return field["value"]
        raise GradescopeError("Could not find CSRF token on login page.")

    # -- scraping -----------------------------------------------------------
    def get_courses(
        self,
        include_inactive: bool = False,
        exclude: list[str] | None = None,
    ) -> list[dict]:
        """Return [{'id': '12345', 'name': 'CS 61A'}] for enrolled courses.

        By default only *active* terms are returned. Gradescope buries older
        courses in a `.courseList--inactiveCourses` block; syncing those would
        dump dozens of finished assignments onto the calendar.

        `exclude` is a list of case-insensitive substrings (or course ids);
        any course whose name contains one, or whose id equals one, is dropped.
        """
        exclude_tokens = [e.strip().lower() for e in (exclude or []) if e.strip()]

        def is_excluded(cid: str, name: str) -> bool:
            low = name.lower()
            return any(tok == cid or tok in low for tok in exclude_tokens)

        resp = self.session.get(f"{BASE}/account")
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "html.parser")

        # Course boxes inside the inactive block are past terms — skip them.
        inactive_ids: set[int] = set()
        if not include_inactive:
            block = soup.select_one(".courseList--inactiveCourses")
            if block:
                inactive_ids = {id(a) for a in block.select("a.courseBox")}

        courses = []
        seen = set()
        for a in soup.select("a.courseBox"):
            if id(a) in inactive_ids:
                continue
            href = a.get("href", "")
            m = re.search(r"/courses/(\d+)", href)
            if not m:
                continue
            cid = m.group(1)
            if cid in seen:
                continue
            seen.add(cid)
            short = a.select_one(".courseBox--shortname")
            name = (short.get_text(strip=True) if short else a.get_text(" ", strip=True))
            if is_excluded(cid, name):
                continue
            courses.append({"id": cid, "name": name})
        return courses

    def get_assignments(
        self,
        course_id: str,
        course_name: str,
        exclude: list[str] | None = None,
    ) -> list[Assignment]:
        """Scrape a course's assignments.

        `exclude` is a list of case-insensitive substrings; any assignment
        whose name contains one is dropped (e.g. 'EE 213A' to skip the grad
        variants in a combined 113/213A course).
        """
        exclude_tokens = [e.strip().lower() for e in (exclude or []) if e.strip()]

        resp = self.session.get(f"{BASE}/courses/{course_id}")
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "html.parser")

        table = soup.select_one("#assignments-student-table") or soup.find("table")
        if not table:
            return []

        out: list[Assignment] = []
        for row in table.select("tbody tr"):
            name_cell = row.select_one("th.table--primaryLink") or row.find(["th", "td"])
            if not name_cell:
                continue

            # Submitted assignments are <a> links to the submission; not-yet-
            # submitted ones are <button class="js-submitAssignment"> carrying
            # the assignment id + title in data- attributes.
            link = name_cell.find("a")
            button = name_cell.find("button")

            assignment_id = None
            url = f"{BASE}/courses/{course_id}"
            if link and link.get("href"):
                url = BASE + link["href"] if link["href"].startswith("/") else link["href"]
                m = re.search(r"/assignments/(\d+)", link["href"])
                if m:
                    assignment_id = m.group(1)
            if assignment_id is None and button and button.get("data-assignment-id"):
                assignment_id = button["data-assignment-id"]
                url = f"{BASE}/courses/{course_id}/assignments/{assignment_id}"

            name = ""
            if button and button.get("data-assignment-title"):
                name = button["data-assignment-title"].strip()
            if not name:
                name = name_cell.get_text(strip=True)
            if not name:
                continue

            low = name.lower()
            if any(tok in low for tok in exclude_tokens):
                continue

            if assignment_id:
                gid = f"{course_id}-{assignment_id}"
            else:
                # No id (rare): deterministic slug so re-runs stay stable.
                slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
                gid = f"{course_id}-{slug}"

            due_at, late_due_at = self._parse_due(row)

            out.append(
                Assignment(
                    gid=gid,
                    name=name,
                    course_name=course_name,
                    due_at=due_at,
                    submitted=self._parse_submitted(row),
                    url=url,
                    late_due_at=late_due_at,
                )
            )
        return out

    @staticmethod
    def _parse_due(row) -> tuple[dt.datetime | None, dt.datetime | None]:
        """Return (regular_due, late_due). A row has up to two dueDate <time>
        elements: the normal deadline first, then an optional 'Late Due Date'."""
        parsed: list[dt.datetime] = []
        for t in row.select("time.submissionTimeChart--dueDate"):
            raw = t.get("datetime") or t.get_text(strip=True)
            if not raw:
                continue
            try:
                parsed.append(dateparser.parse(raw))
            except (ValueError, OverflowError):
                continue
        if not parsed:
            return None, None
        if len(parsed) == 1:
            return parsed[0], None
        return parsed[0], parsed[1]

    @staticmethod
    def _parse_submitted(row) -> bool:
        status = row.select_one(".submissionStatus, .submissionStatus--text")
        text = (status.get_text(" ", strip=True).lower() if status else row.get_text(" ", strip=True).lower())
        if "no submission" in text or "not submitted" in text:
            return False
        if "submitted" in text:
            return True
        # A graded assignment shows a score like "18.0 / 20.0" -> submitted.
        if row.select_one(".submissionStatus--score") or re.search(r"\d+(\.\d+)?\s*/\s*\d+", text):
            return True
        return False
