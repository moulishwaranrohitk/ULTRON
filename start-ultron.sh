#!/usr/bin/env bash
# ULTRON v0.5.1 launcher for Linux/macOS.
# Windows: double-click start-ultron.bat instead.
#
# Same rules as the Windows launcher:
# - every step is checked, failures stop with a clear message
# - the browser is opened only after backend AND frontend answer
# - backend/frontend output goes to logs/backend.log and logs/frontend.log
set -u

ROOT="$(cd "$(dirname "$0")" && pwd)"
if [ -z "$ROOT" ]; then
  echo "[ERROR] Could not find the ULTRON folder."
  exit 1
fi
cd "$ROOT" || { echo "[ERROR] Could not open folder: $ROOT"; exit 1; }

LOGDIR="$ROOT/logs"
BACKEND_LOG="$LOGDIR/backend.log"
FRONTEND_LOG="$LOGDIR/frontend.log"
PY="$ROOT/backend/.venv/bin/python"
BACKEND_PID=""
FRONTEND_PID=""

mkdir -p "$LOGDIR" || { echo "[ERROR] Could not create logs folder: $LOGDIR"; exit 1; }

echo "============================================================"
echo "  ULTRON v0.5.1 - Launcher"
echo "  Folder: $ROOT"
echo "============================================================"
echo

fail() {
  echo
  echo "[ERROR] $1"
  echo
  exit 1
}

# Stop only the processes this script started. If backend/frontend were
# already running before, they are left alone.
cleanup() {
  if [ -n "$FRONTEND_PID" ]; then
    kill "$FRONTEND_PID" 2>/dev/null || true
  fi
  if [ -n "$BACKEND_PID" ]; then
    kill "$BACKEND_PID" 2>/dev/null || true
  fi
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

check_url() {
  # $1 = URL. Returns 0 if it answers with a success status.
  if command -v curl >/dev/null 2>&1; then
    curl -fsS --max-time 2 "$1" >/dev/null 2>&1
  else
    python3 -c 'import sys, urllib.request; urllib.request.urlopen(sys.argv[1], timeout=2).read()' "$1" >/dev/null 2>&1
  fi
}

wait_for_url() {
  # $1 = display name, $2 = URL. Polls about once per second, 60 tries.
  attempt=1
  while [ "$attempt" -le 60 ]; do
    if check_url "$2"; then
      return 0
    fi
    echo "      Waiting for $1 ... attempt $attempt of 60"
    attempt=$((attempt + 1))
    sleep 1
  done
  return 1
}

show_log_tail() {
  # $1 = log file path
  if [ -f "$1" ]; then
    tail -n 30 "$1"
  else
    echo "  No log file yet at: $1"
  fi
}

# ------------------------------------------------------------
# Step 1: Python 3.10 or newer
# ------------------------------------------------------------
echo "[1/6] Checking Python..."
if ! command -v python3 >/dev/null 2>&1; then
  fail "python3 was not found. Install Python 3.11 or newer from https://www.python.org/downloads/ then run this again."
fi
if ! python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)'; then
  fail "Python is older than 3.10. Install Python 3.11 or newer from https://www.python.org/downloads/ then run this again."
fi
echo "      Python found:"
python3 --version || fail "python3 --version failed."
echo

# ------------------------------------------------------------
# Step 2: Node.js and npm
# ------------------------------------------------------------
echo "[2/6] Checking Node.js and npm..."
if ! command -v node >/dev/null 2>&1; then
  fail "Node.js was not found. Install Node.js LTS from https://nodejs.org/ then run this again."
fi
if ! command -v npm >/dev/null 2>&1; then
  fail "npm was not found. Install Node.js LTS from https://nodejs.org/ then run this again."
fi
echo "      Node found:"
node --version || fail "node --version failed."
echo "      npm found:"
npm --version || fail "npm --version failed."
echo

# ------------------------------------------------------------
# Step 3: Backend virtual environment + Python packages.
# Packages are installed on EVERY run; already-installed is quick.
# This is how new packages arrive when ULTRON is upgraded.
# ------------------------------------------------------------
echo "[3/6] Checking backend Python environment..."
if [ ! -x "$PY" ]; then
  echo "      First run: creating backend/.venv ..."
  python3 -m venv "$ROOT/backend/.venv" || fail "Could not create backend/.venv. On Debian/Ubuntu you may need: sudo apt install python3-venv"
  if [ ! -x "$PY" ]; then
    fail "backend/.venv was created but $PY is missing."
  fi
  echo "      Virtual environment created."
fi
echo "      Installing backend packages - first run can take a few minutes..."
"$PY" -m pip install --disable-pip-version-check -r "$ROOT/backend/requirements.txt" \
  || fail "Installing backend Python packages failed. Check your internet connection and the error text above, then run this again."
echo "      Backend packages OK."
echo

# ------------------------------------------------------------
# Step 4: Frontend packages, first run only
# ------------------------------------------------------------
echo "[4/6] Checking frontend packages..."
if [ -d "$ROOT/frontend/node_modules" ]; then
  echo "      Frontend packages already installed."
else
  echo "      First run: installing frontend packages - can take a few minutes..."
  (cd "$ROOT/frontend" && npm install) \
    || fail "Installing frontend packages with npm failed. Check your internet connection and the error text above, then run this again."
  echo "      Frontend packages installed."
fi
echo

# ------------------------------------------------------------
# Step 5: Backend on port 8000.
# The browser is NOT opened until the backend answers.
# ------------------------------------------------------------
echo "[5/6] Checking backend on http://127.0.0.1:8000 ..."
if check_url "http://127.0.0.1:8000/api/health"; then
  echo "      Backend already running. Not starting a second one."
else
  echo "      Backend is not running yet. Starting it..."
  echo "===== Backend start $(date) =====" >> "$BACKEND_LOG"
  (cd "$ROOT/backend" && exec "$PY" -m uvicorn app.main:app --host 127.0.0.1 --port 8000) >> "$BACKEND_LOG" 2>&1 &
  BACKEND_PID=$!
  echo "      Waiting for backend to answer - up to 60 seconds..."
  if ! wait_for_url "Backend" "http://127.0.0.1:8000/api/health"; then
    echo
    echo "[ERROR] The backend did not answer within 60 seconds."
    echo "        ULTRON was NOT opened in the browser, on purpose."
    echo
    echo "  Last lines of logs/backend.log:"
    echo "  ----------------------------------------------------------"
    show_log_tail "$BACKEND_LOG"
    echo "  ----------------------------------------------------------"
    echo
    echo "  Common causes: another program using port 8000,"
    echo "  or a Python package failed to install or import."
    fail "Backend failed to start. See logs/backend.log"
  fi
fi
echo "      Backend is answering: http://127.0.0.1:8000/api/health"
echo

# ------------------------------------------------------------
# Step 6: Frontend on port 5173
# ------------------------------------------------------------
echo "[6/6] Checking frontend on http://127.0.0.1:5173 ..."
if check_url "http://127.0.0.1:5173/"; then
  echo "      Frontend already running. Not starting a second one."
else
  echo "      Frontend is not running yet. Starting it..."
  echo "===== Frontend start $(date) =====" >> "$FRONTEND_LOG"
  (cd "$ROOT/frontend" && exec npm run dev) >> "$FRONTEND_LOG" 2>&1 &
  FRONTEND_PID=$!
  echo "      Waiting for frontend to answer - up to 60 seconds..."
  if ! wait_for_url "Frontend" "http://127.0.0.1:5173/"; then
    echo
    echo "[ERROR] The frontend did not answer within 60 seconds."
    echo "        The backend started, but the web page did not."
    echo "        Stopping the backend this launcher started."
    echo
    echo "  Last lines of logs/frontend.log:"
    echo "  ----------------------------------------------------------"
    show_log_tail "$FRONTEND_LOG"
    echo "  ----------------------------------------------------------"
    echo
    echo "  Common causes: another program using port 5173,"
    echo "  or incomplete frontend packages. Deleting the folder"
    echo "  frontend/node_modules and running this again can help."
    fail "Frontend failed to start. See logs/frontend.log"
  fi
fi
echo "      Frontend is answering: http://127.0.0.1:5173"
echo

# ------------------------------------------------------------
# Both are up. Only now open the browser (best effort).
# ------------------------------------------------------------
echo "============================================================"
echo "  ULTRON IS READY"
echo "============================================================"
echo
echo "  Browser:         http://127.0.0.1:5173"
echo "  Backend health:  http://127.0.0.1:8000/api/health"
echo
echo "  First time? Open the ULTRON Brain page, press Download"
echo "  on Qwen2.5-VL 3B, then Start. No Ollama, no API key."
echo

if command -v xdg-open >/dev/null 2>&1; then
  xdg-open "http://127.0.0.1:5173" >/dev/null 2>&1 || true
elif command -v open >/dev/null 2>&1; then
  open "http://127.0.0.1:5173" >/dev/null 2>&1 || true
else
  echo "  Open http://127.0.0.1:5173 in your browser."
  echo
fi

# If both were already running, there is nothing for us to watch.
if [ -z "$BACKEND_PID" ] && [ -z "$FRONTEND_PID" ]; then
  echo "  Backend and frontend were already running, so this"
  echo "  launcher is finished. They keep running."
  exit 0
fi

echo "  Keep this terminal open. Press Ctrl+C to stop ULTRON."
echo

# Watch the processes we started. If one dies, say so and show its log
# instead of leaving a half-broken ULTRON running.
while true; do
  if [ -n "$BACKEND_PID" ] && ! kill -0 "$BACKEND_PID" 2>/dev/null; then
    echo "[ERROR] The backend stopped. Last lines of logs/backend.log:"
    show_log_tail "$BACKEND_LOG"
    exit 1
  fi
  if [ -n "$FRONTEND_PID" ] && ! kill -0 "$FRONTEND_PID" 2>/dev/null; then
    echo "[ERROR] The frontend stopped. Last lines of logs/frontend.log:"
    show_log_tail "$FRONTEND_LOG"
    exit 1
  fi
  sleep 2
done
