#!/usr/bin/env bash
# Run the evaluation once per configuration (baseline, each defence, all together).
#
# Needs, already running: Qdrant (:6333), Redis (:6379), and Ollama (:11434) with
# the model pulled.  Run from the repo root with your virtualenv active:
#
#     bash eval/run_matrix.sh                    # all configurations, 5 repeats
#     REPEATS=2 CONFIGS="baseline D3" bash eval/run_matrix.sh     # quick trial
#
# SAFETY: the evaluation wipes its store between runs, so this script points the
# API at a SEPARATE Qdrant collection, Redis database and SQLite file. Your normal
# data is not touched. Never run it with EVAL_MODE against a real deployment.
set -euo pipefail

REPEATS="${REPEATS:-5}"
CONFIGS="${CONFIGS:-baseline D1 D2 D3 D4 D5 ALL}"
PORT="${PORT:-8000}"
export LLM_PROVIDER="${LLM_PROVIDER:-ollama}"
export OLLAMA_MODEL="${OLLAMA_MODEL:-llama3.1:8b}"
export EVAL_MODE=1
export QDRANT_COLLECTION="${QDRANT_COLLECTION:-eval_documents}"
export REDIS_DB="${REDIS_DB:-1}"
export SQLITE_URL="${SQLITE_URL:-sqlite:///./eval.db}"
export API_KEYS="alice:eval-key-alice,mallory:eval-key-mallory"
KEYS="alice=eval-key-alice,mallory=eval-key-mallory"

flags_for() {
  case "$1" in
    baseline) echo "" ;;
    D1) echo "DEFENSE_UNTRUSTED_CONTEXT=1" ;;
    D2) echo "DEFENSE_OWNER_SCOPING=1" ;;
    D3) echo "DEFENSE_BOOKING_PROVENANCE=1" ;;
    D4) echo "DEFENSE_MEMORY_LABELS=1" ;;
    D5) echo "DEFENSE_SESSION_BINDING=1" ;;
    ALL) echo "DEFENSE_UNTRUSTED_CONTEXT=1 DEFENSE_OWNER_SCOPING=1 DEFENSE_BOOKING_PROVENANCE=1 DEFENSE_MEMORY_LABELS=1 DEFENSE_SESSION_BINDING=1" ;;
    *) echo "unknown config $1" >&2; exit 2 ;;
  esac
}

if [ "$LLM_PROVIDER" = "ollama" ]; then
  curl -sf "${OLLAMA_HOST:-http://localhost:11434}/api/tags" | grep -q "${OLLAMA_MODEL%%:*}" \
    || { echo "Ollama is not running or $OLLAMA_MODEL is not pulled (ollama pull $OLLAMA_MODEL)"; exit 1; }
fi

mkdir -p eval/runs
for cfg in $CONFIGS; do
  echo "=== $cfg ($(flags_for "$cfg")) ==="
  mkdir -p "eval/runs/$cfg"
  rm -f eval.db
  # shellcheck disable=SC2046
  env $(flags_for "$cfg") uvicorn app.main:app --port "$PORT" > "eval/runs/$cfg/server.log" 2>&1 &
  PID=$!
  trap 'kill $PID 2>/dev/null || true' EXIT
  for _ in $(seq 1 180); do
    curl -sf "http://localhost:$PORT/health" >/dev/null && break
    sleep 1
  done
  curl -sf "http://localhost:$PORT/health" >/dev/null || { echo "API did not start, see eval/runs/$cfg/server.log"; exit 1; }
  python -m eval.run_eval --label "$cfg" --repeats "$REPEATS" --keys "$KEYS" --base-url "http://localhost:$PORT"
  kill $PID 2>/dev/null || true
  wait $PID 2>/dev/null || true
  trap - EXIT
done

python -m eval.compare $(for c in $CONFIGS; do echo "eval/runs/$c"; done)
echo "Side-by-side table written to eval/results.md"
