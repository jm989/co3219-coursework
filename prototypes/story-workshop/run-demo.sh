#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
if [[ ! -x .venv/bin/python ]]; then
  python3 -m venv .venv
fi
.venv/bin/python -m pip install -r requirements.txt
pids=()
cleanup() {
  if (( ${#pids[@]} )); then
    kill "${pids[@]}" 2>/dev/null || true
    wait "${pids[@]}" 2>/dev/null || true
  fi
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
for entry in plot:8101 character:8102 continuity:8103; do
  AGENT_ROLE="${entry%:*}" INFERENCE_MODE=mock .venv/bin/python -m uvicorn \
    storytelling.worker:app --host 127.0.0.1 --port "${entry#*:}" &
  pids+=("$!")
done
for port in 8101 8102 8103; do
  for attempt in {1..25}; do
    if curl -fsS "http://127.0.0.1:$port/health" >/dev/null 2>&1; then
      break
    fi
    sleep 0.2
  done
  curl -fsS "http://127.0.0.1:$port/health" >/dev/null
done
echo 'Open http://127.0.0.1:8080/?story=demo. Press Ctrl+C to stop.'
BACKEND_MODE=demo PLOT_WORKER_URL=http://127.0.0.1:8101 \
  CHARACTER_WORKER_URL=http://127.0.0.1:8102 CONTINUITY_WORKER_URL=http://127.0.0.1:8103 \
  .venv/bin/python -m uvicorn storytelling.coordinator:app --host 127.0.0.1 --port 8080 &
pids+=("$!")
wait "${pids[3]}"
