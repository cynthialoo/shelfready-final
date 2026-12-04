#!/bin/bash
# Freeze-day evaluation: every experiment once, on the frozen code, in one go (about 12 hours on the M-series Mac;
# start it in the evening of 11/29). Writes eval/results/freeze_<split>_<time>/ with a manifest (what was frozen),
# one log per step, timing.csv and RESULTS.md (which result folder belongs to which step).
#   SPLIT=test bash eval/freeze_run.sh                                   # the real run, once
#   SPLIT=dev LIMIT=3 JUDGE_SPLITS=dev bash eval/freeze_run.sh           # rehearsal: same steps, 3 dev products
# Options: SHOPPER_VARIANTS (default base,v0; set to the variants adopted on dev), SETUP (shopper/uniqueness product set).
# (no "set -u": macOS bash 3.2 treats an empty array as unbound)
cd "$(dirname "$0")/.." || exit 1
SPLIT=${SPLIT:-test}
LIMIT=${LIMIT:-}
JUDGE_SPLITS=${JUDGE_SPLITS:-"holdout category_holdout"}
SHOPPER_VARIANTS=${SHOPPER_VARIANTS:-base,v0}
if [ "$SPLIT" = test ]; then SETUP=${SETUP:-data/eval/abo100/freeze_setup_test.json}; else SETUP=${SETUP:-data/eval/shopper_setup.json}; fi
PY=.venv/bin/python
export MODE=local OLLAMA_URL=${OLLAMA_URL:-http://localhost:11434} IMAGE_BACKEND=${IMAGE_BACKEND:-diffusers} DEVICE=${DEVICE:-mps} PYTHONUNBUFFERED=1
LIM=()
[ -n "$LIMIT" ] && LIM=(--limit "$LIMIT")
OUT="eval/results/freeze_${SPLIT}_$(date +%Y%m%d-%H%M)"
mkdir -p "$OUT"
echo "step,exit_code,seconds" > "$OUT/timing.csv"
step() {
  local name=$1; shift
  echo "== $(date +%H:%M:%S) $name"
  local t0; t0=$(date +%s)
  "$@" > "$OUT/$name.log" 2>&1
  local rc=$?
  local dt=$(( $(date +%s) - t0 ))
  echo "   exit $rc, ${dt}s"
  echo "$name,$rc,$dt" >> "$OUT/timing.csv"
  tail -3 "$OUT/$name.log" | sed 's/^/   | /'
}
latest() { ls -td eval/results/"$1"_* 2>/dev/null | head -1; }

{
  echo "Freeze manifest $(date)"; echo "split=$SPLIT limit=${LIMIT:-all} judge_splits=$JUDGE_SPLITS shopper_variants=$SHOPPER_VARIANTS setup=$SETUP"
  echo; echo "## models"; ollama list 2>/dev/null
  echo; echo "## prompt and rule versions"
  grep -h "^PROMPT_VERSION\|^JUDGE_PROMPT_VERSION" backend/generate.py backend/factcheck.py
  echo; echo "## code checksums"; { command -v md5sum >/dev/null && md5sum backend/*.py eval/*.py data/eval/abo100/eval_set.json eval/judge_set/judge_set_v3.jsonl; } || md5 -r backend/*.py eval/*.py data/eval/abo100/eval_set.json eval/judge_set/judge_set_v3.jsonl
} > "$OUT/manifest.txt"

step 00_tests "$PY" -m pytest backend eval -q
for s in $JUDGE_SPLITS; do
  step "01_judge_${s}" "$PY" -m eval.exp_judge --split "$s" --model llama3.1:8b --save-pred "$OUT/judge_pred_${s}.json" --out "$OUT/judge_${s}_model_only.md"
  step "02_judge_${s}_with_rules" "$PY" -m eval.exp_judge --split "$s" --combine "$OUT/judge_pred_${s}.json" --out "$OUT/judge_${s}.md"
done
step 03_copy "$PY" -m eval.exp_copy --split "$SPLIT" "${LIM[@]}" --arms zero_shot,facts_norag,full --platforms amazon,walmart,custom_shop
COPY=$(latest copy)
step 03b_checker "$PY" -m eval.exp_checker --split "$SPLIT" "${LIM[@]}"
step 03c_retry "$PY" -m eval.exp_retry --split "$SPLIT" "${LIM[@]}"
step 04_homogeneity "$PY" -m eval.exp_homogeneity --run "$COPY"
step 05_extraction "$PY" -m eval.exp_extraction --split "$SPLIT" "${LIM[@]}"
step 06_shopper "$PY" -m eval.exp_shopper_v2 variants --split "$SPLIT" "${LIM[@]}" --setup "$SETUP" --variants "$SHOPPER_VARIANTS" --no-retest
step 07_uniqueness "$PY" -m eval.exp_uniqueness_v2 --split "$SPLIT" "${LIM[@]}" --setup "$SETUP"
{
  echo "# Freeze run ($SPLIT) $(date)"; echo
  echo "| step | result folder |"; echo "|---|---|"
  echo "| copy (zero_shot / facts_norag / full) | $COPY |"
  for x in checker retry homogeneity extraction shopper2 uniqueness2; do echo "| $x | $(latest $x) |"; done
  echo; echo "Judge reports: $(ls "$OUT"/judge_*.md 2>/dev/null | tr '\n' ' ')"
  echo; echo '## timing (seconds)'; cat "$OUT/timing.csv"
} > "$OUT/RESULTS.md"
echo "done: $OUT"
