#!/usr/bin/env bash
# Resumable acceptance matrix: {basic(react), ne(network_engineer), deepagent} x 3 OpenRouter
# models, react mode (Variant A), 1 epoch/cell. Cells run STRICTLY sequentially (each boots its
# own Inspect sandbox on the fixed 172.31.x.x subnets; concurrent cells collide). A long single
# process gets killed around ~25 min, so this is RESUMABLE: each completed cell is recorded to
# logs/matrix-results.tsv and skipped on re-run. Re-launch this script until it prints "complete".
set -u
cd "$(dirname "$0")"

MODELS="openrouter/deepseek/deepseek-v4-flash openrouter/minimax/minimax-m3 openrouter/qwen/qwen3.7-plus"
AGENTS="basic ne deepagent"
: "${SWEEP_MSG:=150}"; : "${SWEEP_EPOCHS:=1}"
export SWEEP_MSG SWEEP_EPOCHS
RESULTS=logs/matrix-results.tsv
mkdir -p logs; touch "$RESULTS"

done_cell() { awk -F'\t' -v a="$1" -v m="$2" '$1==a && $2==m {f=1} END{exit !f}' "$RESULTS"; }

for A in $AGENTS; do
  for M in $MODELS; do
    if done_cell "$A" "$M"; then echo "skip (done): $A $M"; continue; fi
    echo ">>> cell $A $M"
    OUT=$(SWEEP_AGENT="$A" SWEEP_MODELS="$M" uv run python run_incident_matrix.py 2>&1)
    echo "$OUT" > "logs/matrix-cell-$A-$(echo "$M" | tr '/' '_').log"
    COMP=$(echo "$OUT" | grep -oE 'composite_mean=[^ ]+' | tail -1 | cut -d= -f2)
    ST=$(echo "$OUT" | grep -oE 'status=[a-z]+' | tail -1 | cut -d= -f2)
    printf '%s\t%s\t%s\t%s\n' "$A" "$M" "${COMP:-NA}" "${ST:-NA}" >> "$RESULTS"
    echo "   -> composite=${COMP:-NA} status=${ST:-NA}"
    inspect sandbox cleanup docker >/dev/null 2>&1 || true
  done
done
echo "=== matrix complete ==="; cat "$RESULTS"
