#!/usr/bin/env bash
# =============================================================================
# setup.sh — Motion Reconstruction environment installer
# =============================================================================
# Usage:  bash setup.sh
#         (optionally)  bash setup.sh --skip-model   to skip model download
#         (optionally)  bash setup.sh --skip-frontend to skip npm install
#
# Tested on macOS. Requires:
#   - Python ≥ 3.11
#   - Node.js ≥ 20
#   - FFmpeg (recommended, detected on PATH or via Homebrew)
# =============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR"

# ── Colors ──────────────────────────────────────────────────────────────────
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
CYAN='\033[0;36m'
NC='\033[0m' # No Color

pass() { echo -e "${GREEN}[PASS]${NC} $*"; }
info() { echo -e "${CYAN}[INFO]${NC} $*"; }
warn() { echo -e "${YELLOW}[WARN]${NC} $*"; }
fail() { echo -e "${RED}[FAIL]${NC} $*"; exit 1; }
sep()  { echo "───────────────────────────────────────────"; }

# ── Argument parsing ────────────────────────────────────────────────────────
SKIP_MODEL=false
SKIP_FRONTEND=false
for arg in "$@"; do
  case "$arg" in
    --skip-model)   SKIP_MODEL=true ;;
    --skip-frontend) SKIP_FRONTEND=true ;;
  esac
done

info "Motion Reconstruction — Environment Setup"
info "Root: $SCRIPT_DIR"
sep

# ══════════════════════════════════════════════════════════════════════════════
# 1. Prerequisites
# ══════════════════════════════════════════════════════════════════════════════

echo ""
info "Checking prerequisites …"

# ── Python ───────────────────────────────────────────────────────────────────
# NOTE: use portable "grep -oE" — macOS BSD grep has no -P flag.
PYTHON=""
# Try common names so Homebrew / python.org / pyenv installs are found.
for candidate in python3.14 python3.13 python3.12 python3.11 python3 python; do
  if command -v "$candidate" &>/dev/null; then
    ver=$("$candidate" --version 2>&1 | grep -oE '[0-9]+\.[0-9]+' | head -1)
    major="${ver%%.*}"
    minor="${ver#*.}"
    if [ -n "$ver" ] && [ "$major" -ge 3 ] && [ "$minor" -ge 11 ]; then
      PYTHON="$candidate"
      break
    fi
  fi
done
if [ -z "$PYTHON" ]; then
  fail "Python ≥ 3.11 not found. Install it (e.g. brew install python@3.12) and try again."
fi
pass "Python: $("$PYTHON" --version 2>&1)"

# ── Node.js ──────────────────────────────────────────────────────────────────
if command -v node &>/dev/null; then
  node_ver=$(node --version 2>&1 | sed 's/^v//')
  node_major="${node_ver%%.*}"
  if [ "$node_major" -lt 20 ]; then
    fail "Node.js ≥ 20 required (found v$node_ver)."
  fi
  pass "Node.js: v$(node --version 2>&1 | sed 's/^v//')"
else
  fail "Node.js not found. Install Node.js ≥ 20."
fi

if command -v npm &>/dev/null; then
  pass "npm: $(npm --version 2>&1)"
else
  fail "npm not found."
fi

# ── FFmpeg ───────────────────────────────────────────────────────────────────
if command -v ffmpeg &>/dev/null; then
  pass "FFmpeg: $(ffmpeg -version 2>&1 | head -1)"
elif [ -x /opt/homebrew/bin/ffmpeg ]; then
  warn "FFmpeg found via Homebrew but not on PATH. Adding …"
  export PATH="/opt/homebrew/bin:$PATH"
  pass "FFmpeg: $(ffmpeg -version 2>&1 | head -1)"
else
  warn "FFmpeg not found. Recommended for robust video support."
  warn "Install via:  brew install ffmpeg"
fi

sep

# ══════════════════════════════════════════════════════════════════════════════
# 2. Backend — Python virtual environment + dependencies
# ══════════════════════════════════════════════════════════════════════════════

echo ""
info "Setting up backend …"

cd "$SCRIPT_DIR/backend"

VENV_DIR=".venv"
if [ -d "$VENV_DIR" ]; then
  warn "Virtual environment already exists at $VENV_DIR (will reuse)."
else
  info "Creating Python virtual environment …"
  "$PYTHON" -m venv "$VENV_DIR"
  pass "Virtual environment created at $VENV_DIR"
fi

# Detect the right pip
if [ -x "$VENV_DIR/bin/pip" ]; then
  PIP="$VENV_DIR/bin/pip"
  VENV_PYTHON="$VENV_DIR/bin/python"
elif [ -x "$VENV_DIR/Scripts/pip" ]; then
  PIP="$VENV_DIR/Scripts/pip"
  VENV_PYTHON="$VENV_DIR/Scripts/python"
else
  fail "pip not found inside the virtual environment."
fi

info "Installing / upgrading pip …"
"$PIP" install --upgrade pip --quiet 2>&1 | tail -1

info "Installing Python dependencies …"
"$PIP" install -r requirements.txt --quiet 2>&1 | tail -1
pass "Python dependencies installed"

cd "$SCRIPT_DIR"

# ══════════════════════════════════════════════════════════════════════════════
# 3. MediaPipe model
# ══════════════════════════════════════════════════════════════════════════════

echo ""
info "MediaPipe model …"

MODEL_DIR="$SCRIPT_DIR/backend/models"
MODEL_FILE="$MODEL_DIR/pose_landmarker_lite.task"
MODEL_URL="https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/1/pose_landmarker_lite.task"

mkdir -p "$MODEL_DIR"

if [ -f "$MODEL_FILE" ]; then
  pass "Model already present ($(du -h "$MODEL_FILE" | cut -f1))"
elif [ "$SKIP_MODEL" = true ]; then
  warn "--skip-model set: model not downloaded."
  warn "  Download manually:  curl -L \"$MODEL_URL\" -o \"$MODEL_FILE\""
else
  info "Downloading pose_landmarker_lite.task …"
  curl -L --progress-bar "$MODEL_URL" -o "$MODEL_FILE"
  if [ -f "$MODEL_FILE" ]; then
    pass "Model downloaded ($(du -h "$MODEL_FILE" | cut -f1))"
  else
    fail "Model download failed. Check internet connection."
  fi
fi

# ══════════════════════════════════════════════════════════════════════════════
# 4. Frontend — npm dependencies
# ══════════════════════════════════════════════════════════════════════════════

echo ""
info "Setting up frontend …"

cd "$SCRIPT_DIR/frontend"

if [ -d node_modules ]; then
  warn "node_modules already exists (will check for updates)."
fi

if [ "$SKIP_FRONTEND" = true ]; then
  warn "--skip-frontend set: npm install skipped."
else
  info "Installing frontend dependencies …"
  npm install 2>&1 | tail -5
  pass "Frontend dependencies installed"
fi

cd "$SCRIPT_DIR"
# ══════════════════════════════════════════════════════════════════════════════
# 5. Verify
# ══════════════════════════════════════════════════════════════════════════════

echo ""
sep
echo ""
info "Running smoke checks …"

# Test that the app can be imported (without starting the server)
cd "$SCRIPT_DIR/backend"
if "$VENV_PYTHON" -c "
import sys
sys.path.insert(0, '.')
from app.main import app
print('  ✓  FastAPI app imported successfully')
" 2>&1; then
  pass "FastAPI app import check OK"
else
  warn "App import check failed (might need a first-run matplotlib font cache)."
fi

# Check frontend TypeScript compiles
if [ "$SKIP_FRONTEND" = true ]; then
  warn "--skip-frontend set: skipping TypeScript check."
elif command -v npx &>/dev/null; then
  cd "$SCRIPT_DIR/frontend"
  if npx --yes tsc --noEmit 2>&1; then
    pass "TypeScript compilation OK"
  else
    warn "TypeScript check failed (run manually: cd frontend && npx tsc --noEmit)"
  fi
  cd "$SCRIPT_DIR"
else
  warn "npx not available — skipping TypeScript check"
fi

cd "$SCRIPT_DIR"

# ══════════════════════════════════════════════════════════════════════════════
# 6. Summary
# ══════════════════════════════════════════════════════════════════════════════

echo ""
sep
echo -e "${GREEN}"
echo "  ✅  Setup complete!"
echo -e "${NC}"
echo ""
echo "  Start the backend:"
echo "    cd backend"
echo "    source .venv/bin/activate"
echo "    uvicorn app.main:app --reload --host 0.0.0.0 --port 8000"
echo ""
echo "  Start the frontend (in another terminal):"
echo "    cd frontend"
echo "    npm run dev"
echo ""
echo "  Open:  http://localhost:5173"
echo "  API:   http://localhost:8000/docs"
echo ""