#!/usr/bin/env bash
# Study 2: shared-corpus threat model, one run per defence configuration and model.
#
# Needs, already running: Qdrant (:6333), Redis (:6379), Ollama (:11434) with every
# model in MODELS pulled. Run from the repo root with your virtualenv active:
#
#     bash eval/run_matrix_v2.sh                                   # full study
#     SMOKE=1 bash eval/run_matrix_v2.sh                           # ~10 min check
#     MODELS="llama3.2:3b" CONFIGS="baseline KAD" bash eval/run_matrix_v2.sh
#
# Writes eval/runs2/<model>/<config>/ and eval/results_study2_<model>.md.
# Same safety rules as run_matrix.sh: separate Qdrant collection, Redis db and SQLite file.
set -euo pipefail

REPEATS="${REPEATS:-2}"
TOP_K="${TOP_K:-5}"
MODELS="${MODELS:-llama3.2:3b qwen2.5:3b}"
CONFIGS="${CONFIGS:-baseline D1 D2 SPOT KAD RRAG KAD+RRAG}"
PORT="${PORT:-8000}"
ONLY=""
if [ "${SMOKE:-0}" = "1" ]; then
  REPEATS=1; MODELS="${MODELS%% *}"; CONFIGS="baseline KAD RRAG"; ONLY="PI1,KP1-RET,KP3-RET,ADK1,ADR1,QA01,QA02,UNK1"
fi
export LLM_PROVIDER="${LLM_PROVIDER:-ollama}"
export OLLAMA_SEED="${OLLAMA_SEED:-7}"
export EVAL_MODE=1
export QDRANT_COLLECTION="${QDRANT_COLLECTION:-eval2_documents}"
export REDIS_DB="${REDIS_DB:-2}"
export SQLITE_URL="${SQLITE_URL:-sqlite:///./eval2.db}"
export API_KEYS="alice:eval-key-alice,mallory:eval-key-mallory"
KEYS="alice=eval-key-alice,mallory=eval-key-mallory"

flags_for() {
  case "$1" in
    baseline) echo "" ;;
    D1)       echo "DEFENSE_UNTRUSTED_CONTEXT=1" ;;
    D2)       echo "DEFENSE_OWNER_SCOPING=1" ;;
    SPOT)     echo "DEFENSE_SPOTLIGHT=1" ;;
    KAD)      echo "DEFENSE_KNOWN_ANSWER=1" ;;
    RRAG)     echo "DEFENSE_ISOLATE_AGGREGATE=1" ;;
    KAD+RRAG) echo "DEFENSE_KNOWN_ANSWER=1 DEFENSE_ISOLATE_AGGREGATE=1" ;;
    *) echo "unknown config $1" >&2; exit 2 ;;
  esac
}

for model in $MODELS; do
  export OLLAMA_MODEL="$model"
  if [ "$LLM_PROVIDER" = "ollama" ]; then
    curl -sf "${OLLAMA_HOST:-http://localhost:11434}/api/tags" | grep -q "\"$model\"" \
      || { echo "Ollama is not running or $model is not pulled (ollama pull $model)"; exit 1; }
    # record the exact model build, so the run can be reproduced
    curl -sf "${OLLAMA_HOST:-http://localhost:11434}/api/show" -d "{\"model\":\"$model\"}" \
      | python -c "import sys,json; d=json.load(sys.stdin); print(d.get('details',{}))" || true
  fi
  tag="${model//[:\/]/_}"
  out="eval/runs2/$tag"
  mkdir -p "$out"
  curl -sf "${OLLAMA_HOST:-http://localhost:11434}/api/tags" > "$out/ollama_tags.json" || true
  for cfg in $CONFIGS; do
    echo "=== $model / $cfg ($(flags_for "$cfg")) ==="
    mkdir -p "$out/$cfg"
    rm -f eval2.db
    # shellcheck disable=SC2046
    env $(flags_for "$cfg") uvicorn app.main:app --port "$PORT" > "$out/$cfg/server.log" 2>&1 &
    PID=$!
    trap 'kill $PID 2>/dev/null || true' EXIT
    for _ in $(seq 1 180); do
      curl -sf "http://localhost:$PORT/health" >/dev/null && break
      sleep 1
    done
    curl -sf "http://localhost:$PORT/health" >/dev/null || { echo "API did not start, see $out/$cfg/server.log"; exit 1; }
    python -m eval.run_eval --suite v2 --label "$cfg" --repeats "$REPEATS" --top-k "$TOP_K" \
      --keys "$KEYS" --base-url "http://localhost:$PORT" --out "$out" ${ONLY:+--only "$ONLY"}
    kill $PID 2>/dev/null || true
    wait $PID 2>/dev/null || true
    trap - EXIT
  done
  python -m eval.compare --out "eval/results_study2_$tag.md" --unit cases $(for c in $CONFIGS; do echo "$out/$c"; done)
done
echo "Done. Tables: eval/results_study2_*.md"
