# Gradescope → Google Calendar sync

Automatically mirrors your Gradescope assignments into a Google Calendar and
keeps them in sync: deadlines move when Gradescope changes them, and each
event's **title flips from `⬜ … (Due)` to `✅ … (Submitted)`** once you submit.

Runs itself every 30 minutes on GitHub Actions — no browser tab required.

## How it works

1. `gradescope.py` logs in with your email + password and scrapes every
   course → assignment (name, due date, submission status).
2. `calendar_sync.py` upserts each assignment as a calendar event, tagged with
   a private `gradescope_id`. It looks events up by that tag, so re-runs never
   create duplicates — they update the same event in place.
3. `.github/workflows/sync.yml` runs `sync.py`. A free [cron-job.org](https://cron-job.org)
   job triggers it every 30 minutes (GitHub's own `schedule:` cron is unreliable).

## Set it up (no coding needed)

Open the **[setup page](https://theoparker.dev/gradescope/)** and follow
the six steps. It makes your own copy of this repo, saves your logins as
encrypted GitHub secrets, tests them, lets you tick which courses to sync, and
turns on the 30-minute schedule. It runs entirely in your browser and talks only
to GitHub and cron-job.org.

You'll need: a GitHub account, a Google account, a cron-job.org account (free,
email only), and a Gradescope email + password.

To change which courses sync later, run steps 2 and 5 of the page again, or edit
the `GRADESCOPE_EXCLUDE_COURSES` / `GRADESCOPE_EXCLUDE_ASSIGNMENTS` variables
under your copy's **Settings → Secrets and variables → Actions → Variables**.

## For developers

Run locally with the terminal wizard, which creates a virtualenv, checks your
credentials and writes a `.env`:

```bash
bash setup.sh
python test_local.py          # dry run: prints what WOULD sync, writes nothing
python check_calendar.py      # verifies Google Calendar access (test event)
python sync.py                # the real thing
```

To see public copies of this repo, [search GitHub](https://github.com/search?q=%22cytocracy%2Fgradescope%22+path%3Adocs%2Findex.html&type=code).
Setup visits and completions are counted anonymously with GoatCounter.

The setup page is `docs/index.html`, a single static file served by GitHub
Pages. If you fork the project, change `TEMPLATE` at the top of its script.

## Adjusting the scraper

Gradescope has no public API, so the parser relies on the site's HTML.
If courses or assignments come back empty, the CSS selectors in
`get_courses` / `get_assignments` (in `gradescope.py`) need a tweak — paste your
assignments-page HTML and update the selectors there.

## Notes / limits

- **Unofficial, provided as-is.** Gradescope has no API; if its website
  changes, the scraper breaks until someone updates the selectors (PRs welcome).

- **Email + password only.** School SSO (Shibboleth/Duo) logins won't work with
  this scripted login.
- Events are placed as a 30-minute block ending at the deadline, with popup
  reminders 1 day and 1 hour before.
- Assignments with no due date are skipped (nothing to schedule).
- Deleting an assignment in Gradescope does **not** remove its calendar event
  (kept intentionally simple); delete stale events by hand if needed.
