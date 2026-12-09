#!/usr/bin/env bash
#
# Interactive setup wizard for Gradescope → Google Calendar sync.
# Walks you through credentials, verifies each one live, writes a local .env,
# and (optionally) pushes the four GitHub Actions secrets.
#
# Run:  bash setup.sh
#
set -euo pipefail

cd "$(dirname "$0")"
VENV=".venv"
PY="$VENV/bin/python"
ENV_FILE=".env"

bold() { printf "\033[1m%s\033[0m\n" "$1"; }
ok()   { printf "\033[32m✓ %s\033[0m\n" "$1"; }
warn() { printf "\033[33m! %s\033[0m\n" "$1"; }
err()  { printf "\033[31m✗ %s\033[0m\n" "$1"; }
step() { printf "\n\033[1;36m── %s ─────────────────────────────\033[0m\n" "$1"; }
pause(){ read -r -p "   Press Enter when done… " _; }

bold "Gradescope → Google Calendar — setup wizard"
echo "This walks you through the one-time setup and checks each step as you go."
echo "Nothing here is destructive; you can re-run it any time."

# ── 0. Python environment ────────────────────────────────────────────────
step "Step 0 · Python environment"
if ! command -v python3 >/dev/null 2>&1; then
  err "python3 not found. Install Python 3.10+ and re-run."; exit 1
fi
if [ ! -d "$VENV" ]; then
  echo "Creating virtualenv in $VENV …"
  python3 -m venv "$VENV"
fi
echo "Installing dependencies …"
"$VENV/bin/pip" -q install --upgrade pip >/dev/null
"$VENV/bin/pip" -q install -r requirements.txt
ok "Dependencies installed."

# Load any existing values so re-runs are painless.
[ -f "$ENV_FILE" ] && set -a && . "./$ENV_FILE" && set +a || true

# ── 1. Gradescope login ──────────────────────────────────────────────────
step "Step 1 · Gradescope login (email + password)"
warn "This only works with an email+password Gradescope account, NOT school SSO."
read -r -p "   Gradescope email [${GRADESCOPE_EMAIL:-}]: " in_email
GRADESCOPE_EMAIL="${in_email:-${GRADESCOPE_EMAIL:-}}"
read -r -s -p "   Gradescope password (hidden): " GRADESCOPE_PASSWORD; echo
export GRADESCOPE_EMAIL GRADESCOPE_PASSWORD

echo "Verifying login and previewing your assignments…"
if GRADESCOPE_EMAIL="$GRADESCOPE_EMAIL" GRADESCOPE_PASSWORD="$GRADESCOPE_PASSWORD" "$PY" test_local.py; then
  ok "Gradescope login works."
else
  err "Login/preview failed. Fix the credentials (or SSO issue) and re-run."; exit 1
fi

# ── 2. Google service account ────────────────────────────────────────────
step "Step 2 · Google service account"
cat <<'EOG'
   In https://console.cloud.google.com :
     a) Create/select a project.
     b) APIs & Services → Library → enable "Google Calendar API".
     c) APIs & Services → Credentials → Create credentials → Service account.
     d) Open it → Keys → Add key → JSON → download the file.
EOG
while :; do
  read -r -p "   Path to the downloaded service-account JSON: " SA_PATH
  SA_PATH="${SA_PATH/#\~/$HOME}"
  if [ -f "$SA_PATH" ] && "$PY" -c "import json,sys; json.load(open(sys.argv[1]))['client_email']" "$SA_PATH" 2>/dev/null; then
    break
  fi
  err "Not a readable service-account JSON with a client_email. Try again."
done
SA_EMAIL="$("$PY" -c "import json,sys; print(json.load(open(sys.argv[1]))['client_email'])" "$SA_PATH")"
ok "Service account: $SA_EMAIL"

# ── 3. Calendar + sharing ────────────────────────────────────────────────
step "Step 3 · Create a calendar and share it"
echo "   In Google Calendar (calendar.google.com):"
echo "     a) Create a new calendar, e.g. \"Gradescope\"."
echo "     b) Its Settings → Share with specific people → add:"
bold "          $SA_EMAIL"
echo "        with permission: \"Make changes to events\"."
echo "     c) Copy the Calendar ID (…@group.calendar.google.com)."
pause
read -r -p "   Calendar ID [${CALENDAR_ID:-}]: " in_cal
CALENDAR_ID="${in_cal:-${CALENDAR_ID:-}}"

echo "Verifying calendar write access…"
GOOGLE_SERVICE_ACCOUNT_JSON="$(cat "$SA_PATH")"
export GOOGLE_SERVICE_ACCOUNT_JSON CALENDAR_ID
if "$PY" check_calendar.py; then
  ok "Calendar is reachable and writable."
else
  err "Calendar check failed — see the message above (usually the sharing step)."; exit 1
fi

# ── 4. Save local .env ───────────────────────────────────────────────────
step "Step 4 · Save local config (.env)"
umask 177  # .env readable only by you
{
  echo "GRADESCOPE_EMAIL=$GRADESCOPE_EMAIL"
  echo "GRADESCOPE_PASSWORD=$GRADESCOPE_PASSWORD"
  echo "CALENDAR_ID=$CALENDAR_ID"
  echo "GOOGLE_SERVICE_ACCOUNT_JSON=$(cat "$SA_PATH" | tr -d '\n')"
} > "$ENV_FILE"
umask 022
ok "Wrote $ENV_FILE (git-ignored). Local runs: $PY sync.py"

# ── 5. GitHub secrets (optional) ─────────────────────────────────────────
step "Step 5 · GitHub Actions secrets"
if command -v gh >/dev/null 2>&1 && gh auth status >/dev/null 2>&1 && git remote get-url origin >/dev/null 2>&1; then
  read -r -p "   Push the 4 secrets to this repo's GitHub now? [y/N] " yn
  if [[ "$yn" =~ ^[Yy]$ ]]; then
    gh secret set GRADESCOPE_EMAIL       --body "$GRADESCOPE_EMAIL"
    gh secret set GRADESCOPE_PASSWORD    --body "$GRADESCOPE_PASSWORD"
    gh secret set CALENDAR_ID            --body "$CALENDAR_ID"
    gh secret set GOOGLE_SERVICE_ACCOUNT_JSON --body "$(cat "$SA_PATH")"
    ok "Secrets pushed. Enable the workflow in the Actions tab and Run it once."
  else
    warn "Skipped. Add them by hand in GitHub → Settings → Secrets → Actions."
  fi
else
  warn "GitHub CLI not ready (need: gh installed, 'gh auth login', and an 'origin' remote)."
  echo "   Add these 4 repo secrets manually (Settings → Secrets and variables → Actions):"
  echo "     GRADESCOPE_EMAIL, GRADESCOPE_PASSWORD, CALENDAR_ID, GOOGLE_SERVICE_ACCOUNT_JSON"
fi

step "Done"
ok "Setup complete."
echo "  • Preview any time:   $PY test_local.py"
echo "  • Run a real sync:    $PY sync.py"
echo "  • Automatic sync:     turn on the 30-min schedule with step 6 of the setup page (docs/index.html)."
