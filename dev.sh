#!/usr/bin/env bash
# =============================================================================
# dev.sh — Start backend + frontend in background, tail logs
# =============================================================================
# Usage:  bash dev.sh            # start both servers
#         bash dev.sh --stop     # stop both servers
#         bash dev.sh --restart  # restart both
#         bash dev.sh --status   # show log snippets and PIDs
# =============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR"

BACKEND_LOG="/tmp/motion-backend.log"
FRONTEND_LOG="/tmp/motion-frontend.log"
PID_FILE="/tmp/motion-pids"

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
CYAN='\033[0;36m'
NC='\033[0m'

info() { echo -e "${CYAN}[INFO]${NC} $*"; }
pass() { echo -e "${GREEN}[PASS]${NC} $*"; }
warn() { echo -e "${YELLOW}[WARN]${NC} $*"; }
err()  { echo -e "${RED}[ERR]${NC} $*"; }

# ── Load PIDs ────────────────────────────────────────────────────────────────
load_pids() {
  BACKEND_PID=""; FRONTEND_PID=""
  if [ -f "$PID_FILE" ]; then
    read -r BACKEND_PID FRONTEND_PID < "$PID_FILE" 2>/dev/null || true
  fi
}

# ── Check if running ─────────────────────────────────────────────────────────
is_running() {
  local pid=$1 name=$2
  if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then
    return 0
  fi
  return 1
}

# ── Stop ─────────────────────────────────────────────────────────────────────
stop_servers() {
  load_pids
  local killed=false

  if is_running "$BACKEND_PID" "backend"; then
    kill "$BACKEND_PID" 2>/dev/null
    info "Backend (PID $BACKEND_PID) fermato."
    killed=true
  fi

  if is_running "$FRONTEND_PID" "frontend"; then
    kill "$FRONTEND_PID" 2>/dev/null
    info "Frontend (PID $FRONTEND_PID) fermato."
    killed=true
  fi

  # Also kill by process name in case PIDs are stale
  pkill -f "uvicorn app.main" 2>/dev/null && killed=true
  pkill -f "vite.*5173" 2>/dev/null && killed=true

  rm -f "$PID_FILE"

  if [ "$killed" = true ]; then
    pass "Server fermati."
  else
    warn "Nessun server in esecuzione."
  fi
}

# ── Status ───────────────────────────────────────────────────────────────────
show_status() {
  load_pids
  echo ""
  info "Stato server:"
  echo ""

  if is_running "$BACKEND_PID" "backend"; then
    pass "Backend  → PID $BACKEND_PID  http://localhost:8000"
    echo "   Ultime righe log:"
    tail -3 "$BACKEND_LOG" 2>/dev/null | sed 's/^/   /'
  else
    warn "Backend  → fermo"
  fi
  echo ""

  if is_running "$FRONTEND_PID" "frontend"; then
    pass "Frontend → PID $FRONTEND_PID  http://localhost:5173"
    echo "   Ultime righe log:"
    tail -3 "$FRONTEND_LOG" 2>/dev/null | sed 's/^/   /'
  else
    warn "Frontend → fermo"
  fi
  echo ""
}

# ── Start ────────────────────────────────────────────────────────────────────
start_servers() {
  # Check prerequisites
  if ! command -v uvicorn &>/dev/null && ! [ -f backend/.venv/bin/uvicorn ]; then
    err "uvicorn non trovato. Esegui prima: bash setup.sh"
    exit 1
  fi
  if ! [ -d frontend/node_modules ]; then
    err "frontend/node_modules mancante. Esegui prima: bash setup.sh"
    exit 1
  fi

  # Resolve uvicorn path (absolute)
  UVICORN=""
  if [ -f "$SCRIPT_DIR/backend/.venv/bin/uvicorn" ]; then
    UVICORN="$SCRIPT_DIR/backend/.venv/bin/uvicorn"
  elif command -v uvicorn &>/dev/null; then
    UVICORN="$(command -v uvicorn)"
  else
    err "uvicorn non trovato."
    exit 1
  fi

  load_pids

  if is_running "$BACKEND_PID" "backend"; then
    warn "Backend già in esecuzione (PID $BACKEND_PID)."
  else
    info "Avvio backend …"
    cd "$SCRIPT_DIR/backend"
    nohup "$UVICORN" app.main:app --reload --reload-dir app --host 0.0.0.0 --port 8000 > "$BACKEND_LOG" 2>&1 &
    BACKEND_PID=$!
    cd "$SCRIPT_DIR"
    pass "Backend avviato (PID $BACKEND_PID) — log: $BACKEND_LOG"
  fi

  if is_running "$FRONTEND_PID" "frontend"; then
    warn "Frontend già in esecuzione (PID $FRONTEND_PID)."
  else
    info "Avvio frontend …"
    cd "$SCRIPT_DIR/frontend"
    nohup npx vite --host 0.0.0.0 --port 5173 > "$FRONTEND_LOG" 2>&1 &
    FRONTEND_PID=$!
    cd "$SCRIPT_DIR"
    pass "Frontend avviato (PID $FRONTEND_PID) — log: $FRONTEND_LOG"
  fi

  echo "$BACKEND_PID $FRONTEND_PID" > "$PID_FILE"

  # Wait for readiness
  echo ""
  info "Attendo che i server siano pronti …"

  for i in $(seq 1 15); do
    local ready=true
    if ! curl -sf http://localhost:8000/api/health > /dev/null 2>&1; then
      ready=false
    fi
    if ! curl -sf http://localhost:5173 > /dev/null 2>&1; then
      ready=false
    fi
    if [ "$ready" = true ]; then
      echo ""
      pass "Entrambi i server sono attivi!"
      echo ""
      echo "   Frontend:  http://localhost:5173"
      echo "   Backend:   http://localhost:8000"
      echo "   API docs:  http://localhost:8000/docs"
      echo ""
      echo "   Log backend:  tail -f $BACKEND_LOG"
      echo "   Log frontend: tail -f $FRONTEND_LOG"
      echo ""
      return
    fi
    sleep 1
  done

  warn "Tempo scaduto. Verifica i log:"
  echo "   Backend:  tail -20 $BACKEND_LOG"
  echo "   Frontend: tail -20 $FRONTEND_LOG"
}

# ── Main ─────────────────────────────────────────────────────────────────────
case "${1:-}" in
  --stop|-s)
    stop_servers
    ;;
  --restart|-r)
    stop_servers
    sleep 1
    start_servers
    ;;
  --status|-st)
    show_status
    ;;
  *)
    start_servers
    ;;
esac