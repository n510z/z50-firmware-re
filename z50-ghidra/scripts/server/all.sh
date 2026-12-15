#!/usr/bin/env bash
# Three parallel research jobs on the analysed Z50 project (see docs/references/ghidra-server.ru.md):
#  A  work_flow : Z50MmioFlow.java over the full Z50 project (stores -> MMIO, value sources)
#  B  work_z30/z6/z7 : full Ghidra runs of sibling EGs, then match.py against Z50
#  C  work_diff : diffexec.py differential Unicorn sweep (table 0x1136b184 width 3840 vs 3328)
set -u
ROOT=/opt/z50; IN=$ROOT/in
pip install -q --break-system-packages unicorn capstone >/opt/z50/pip.log 2>&1
export JAVA_HOME=$ROOT/jdk PATH=$ROOT/jdk/bin:$PATH GHIDRA_HEADLESS_MAXMEM=96G
cp "$IN"/*.java "$ROOT/scripts/"
# A
PROJ=$(ls -d $ROOT/projects/z50full_*.rep | head -1); PROJ=$(basename "$PROJ" .rep)
mkdir -p $ROOT/work_flow; echo -e "flow\nZ50MmioFlow over $PROJ\n$(date +%s%3N)" > $ROOT/work_flow/phase.txt
( "$ROOT/ghidra/support/analyzeHeadless" "$ROOT/projects" "$PROJ" -process z50-eg-stock.bin -noanalysis -readOnly \
    -scriptPath "$ROOT/scripts" -postScript Z50MmioFlow.java "$ROOT/work_flow" 40 \
    -log "$ROOT/work_flow/headless.log" -scriptlog "$ROOT/work_flow/script.log"; echo $? > $ROOT/work_flow/exit_code ) &
# C
mkdir -p $ROOT/work_diff; echo -e "diffexec\nUnicorn sweep 3840 vs 3328\n$(date +%s%3N)" > $ROOT/work_diff/phase.txt
( DIFF_SEEDS=400 python3 "$IN/diffexec.py" "$IN/z50-eg-stock.bin" "$ROOT/work/export/functions.jsonl" "$ROOT/work_diff" 60 \
    > "$ROOT/work_diff/headless.log" 2>&1; echo $? > $ROOT/work_diff/exit_code ) &
# B
for M in z30 z6 z7; do
  ( WORKDIR=$ROOT/work_$M ENTRIES=$IN/entries-$M.tsv TAG=$M GHIDRA_HEADLESS_MAXMEM=64G \
      bash "$IN/run4.sh" "$IN/$M-eg-stock.bin" 16 full > $ROOT/run_$M.log 2>&1
    mkdir -p $ROOT/work_match
    python3 "$IN/match.py" "$IN/z50-eg-stock.bin" "$ROOT/work/export/functions.jsonl" \
        "$IN/$M-eg-stock.bin" "$ROOT/work_$M/export/functions.jsonl" "$ROOT/work_match/z50-$M.jsonl" 16 \
        > "$ROOT/work_match/z50-$M.summary.json" 2>&1 ) &
done
wait
cd $ROOT && tar -czf $ROOT/z50-research-pack.tar.gz work_flow/export work_diff/diffexec.jsonl work_diff/status.json \
   work_match work_z30/export/functions.jsonl work_z6/export/functions.jsonl work_z7/export/functions.jsonl 2>/dev/null
echo done > $ROOT/all.done