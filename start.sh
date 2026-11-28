#!/usr/bin/env bash
set -Eeuo pipefail

ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_PORT="${BACKEND_PORT:-8000}"
FRONTEND_PORT="${FRONTEND_PORT:-5173}"
BACKEND_PID=""
FRONTEND_PID=""

for command in uv npm node curl setsid; do
  if ! command -v "$command" >/dev/null 2>&1; then
    printf 'Required command not found: %s\n' "$command" >&2
    exit 1
  fi
done

if [[ ! "$BACKEND_PORT" =~ ^[0-9]+$ || ! "$FRONTEND_PORT" =~ ^[0-9]+$ ]]; then
  echo "BACKEND_PORT and FRONTEND_PORT must be port numbers." >&2
  exit 1
fi

ENV_FILE="$ROOT_DIR/backend/.env"
if [[ ! -e "$ENV_FILE" ]]; then
  (umask 077 && : > "$ENV_FILE")
  echo "Created backend/.env. Add LLM provider settings there before generating summaries."
elif [[ ! -r "$ENV_FILE" ]]; then
  echo "backend/.env exists but is not readable; fix its permissions and retry." >&2
  exit 1
fi

echo "Installing backend dependencies..."
uv sync --project "$ROOT_DIR/backend"

if [[ ! -d "$ROOT_DIR/frontend/node_modules" ]]; then
  echo "Installing frontend dependencies..."
  npm ci --prefix "$ROOT_DIR/frontend"
fi

cleanup() {
  local status=$?
  trap - EXIT INT TERM
  for pid in "$BACKEND_PID" "$FRONTEND_PID"; do
    if [[ -n "$pid" ]]; then
      kill -TERM -- "-$pid" 2>/dev/null || true
    fi
  done
  for pid in "$BACKEND_PID" "$FRONTEND_PID"; do
    if [[ -n "$pid" ]]; then
      wait "$pid" 2>/dev/null || true
    fi
  done
  exit "$status"
}

trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

(
  cd "$ROOT_DIR/backend"
  exec setsid uv run uvicorn app.main:app \
    --host 127.0.0.1 \
    --port "$BACKEND_PORT" \
    --env-file .env
) &
BACKEND_PID=$!

(
  cd "$ROOT_DIR/frontend"
  export VITE_BACKEND_URL="${VITE_BACKEND_URL:-http://127.0.0.1:$BACKEND_PORT}"
  exec setsid npm run dev -- --host 127.0.0.1 --port "$FRONTEND_PORT" --strictPort --bypass-lock
) &
FRONTEND_PID=$!

ready=false
for _ in $(seq 1 60); do
  if curl --silent --fail --max-time 1 \
    "http://127.0.0.1:$BACKEND_PORT/api/health" >/dev/null \
    && curl --silent --fail --max-time 1 \
      "http://127.0.0.1:$FRONTEND_PORT/" >/dev/null; then
    ready=true
    break
  fi
  for pid in "$BACKEND_PID" "$FRONTEND_PID"; do
    if ! kill -0 "$pid" 2>/dev/null; then
      printf 'A service exited during startup (pid %s).\n' "$pid" >&2
      exit 1
    fi
  done
  sleep 0.5
done

if [[ "$ready" != true ]]; then
  echo "Timed out waiting for the backend and frontend to become ready." >&2
  exit 1
fi

printf 'UI:      http://127.0.0.1:%s\n' "$FRONTEND_PORT"
printf 'API:     http://127.0.0.1:%s/docs\n' "$BACKEND_PORT"
printf 'WebSocket: ws://127.0.0.1:%s/ws\n' "$BACKEND_PORT"
echo "Press Ctrl+C to stop both services."

if wait -n "$BACKEND_PID" "$FRONTEND_PID"; then
  echo "A service exited unexpectedly." >&2
else
  echo "A service failed; stopping the other service." >&2
fi
exit 1
