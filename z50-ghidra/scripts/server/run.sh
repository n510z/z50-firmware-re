#!/usr/bin/env bash
# Whole-EG Ghidra analysis on a rented Linux server. Usage (as root):
#   bash run.sh <EG.bin> [threads] [full|quick]
# full  = import + seed + Ghidra auto-analysis (mostly single-threaded) + parallel export
# quick = import + seed only (-noanalysis) + parallel export: fast, fewer references
# Layout: /opt/z50/{ghidra,work,in}. Progress: /opt/z50/work/{phase.txt,status.json,headless.log}
# and the status server (status_server.py) on port 1111.
set -euo pipefail
EG=${1:?usage: run.sh EG.bin [threads]}
THREADS=${2:-$(( $(nproc) - 8 ))}
MODE=${3:-full}
ROOT=/opt/z50; IN=$ROOT/in
WORK=$ROOT/work; [ "$MODE" = quick ] && WORK=$ROOT/work_quick
ANALYSIS=(); [ "$MODE" = quick ] && ANALYSIS=(-noanalysis)
WORK=${WORKDIR:-$WORK}; ENTRIES=${ENTRIES:-$IN/entries.tsv}; TAG=${TAG:-z50}
mkdir -p "$WORK" "$ROOT/projects"
echo -e "setup\ninstalling JDK/Ghidra\n$(date +%s%3N)" > "$WORK/phase.txt"

# Ghidra 12.2 requires JDK 25 (application.java.min=25): Eclipse Temurin from Adoptium.
if [ ! -x "$ROOT/jdk/bin/java" ]; then
  wget -q -O "$ROOT/jdk.tgz" 'https://api.adoptium.net/v3/binary/latest/25/ga/linux/x64/jdk/hotspot/normal/eclipse'
  mkdir -p "$ROOT/jdk" && tar -xzf "$ROOT/jdk.tgz" -C "$ROOT/jdk" --strip-components=1
fi
export JAVA_HOME="$ROOT/jdk"; export PATH="$JAVA_HOME/bin:$PATH"
if [ ! -x "$ROOT/ghidra/support/analyzeHeadless" ]; then
  URL=$(python3 "$IN/ghidra_url.py")
  echo "ghidra: $URL" >> "$WORK/setup.log"
  wget -q -O "$ROOT/ghidra.zip" "$URL"
  rm -rf "$ROOT/ghidra_tmp" && unzip -q "$ROOT/ghidra.zip" -d "$ROOT/ghidra_tmp"
  mv "$ROOT"/ghidra_tmp/ghidra_* "$ROOT/ghidra"
fi
sha256sum "$EG" > "$WORK/input.sha256"
mkdir -p "$ROOT/scripts" && cp "$IN"/*.java "$ROOT/scripts/"

# Java heap for the analysis process; decompiler workers are native processes.
# analyzeHeadless ignores MAXMEM; it reads GHIDRA_HEADLESS_MAXMEM (default 2G = GC-bound on this EG).
export GHIDRA_HEADLESS_MAXMEM=${GHIDRA_HEADLESS_MAXMEM:-128G}
PROJECT=${TAG}${MODE}_$(date +%Y%m%d_%H%M%S)
echo -e "analysis\nimport + seed + auto-analysis ($PROJECT)\n$(date +%s%3N)" > "$WORK/phase.txt"
set +e
"$ROOT/ghidra/support/analyzeHeadless" "$ROOT/projects" "$PROJECT" \
  -import "$EG" -processor 'ARM:LE:32:v7' -cspec default \
  -loader BinaryLoader -loader-baseAddr 0x10020000 \
  -scriptPath "$ROOT/scripts" "${ANALYSIS[@]}" \
  -preScript Z50FullSeed.java "$WORK" "$ENTRIES" \
  -postScript Z50FullExport.java "$WORK" "$THREADS" \
  -analysisTimeoutPerFile 86400 -max-cpu "$(nproc)" \
  -log "$WORK/headless.log" -scriptlog "$WORK/script.log"
RC=$?
set -e
echo "$RC" > "$WORK/exit_code"
if [ "$RC" -eq 0 ] && grep -q complete "$WORK/phase.txt"; then
  (cd "$WORK" && tar -czf "$ROOT/$TAG-ghidra-$MODE.tar.gz" export status.json input.sha256 headless.log)
  echo -e "packed\n$ROOT/$TAG-ghidra-$MODE.tar.gz ready\n$(date +%s%3N)" > "$WORK/phase.txt"
else
  echo -e "failed\nanalyzeHeadless exit $RC; see headless.log/script.log\n$(date +%s%3N)" > "$WORK/phase.txt"
fi
