#!/usr/bin/env bash
# Runs the four models on the synthetic answers, draws the graphs and fills the manuscript.
#   scripts/run_synthetic.sh path/to/Manuscript_synthetic_INFEDU.docx
# Needs: .env with the Groq settings, Ollama running with qwen2.5-coder:7b,
# and: pip install python-docx matplotlib
set -euo pipefail
trap 'echo "Stopped. Saved answers are kept."; exit 130' INT
paper=$(cd "$(dirname "$1")" && pwd)/$(basename "$1")
cd "$(dirname "$0")/.."
out=study-data/synthetic-results
export STUDY_LANGUAGE=java LLM_FALLBACK_MODELS=""
export SPRING_AI_RETRY_MAX_ATTEMPTS=5
unfinished=0
args="--study.pilot.gold-file=src/main/resources/pilot/synthetic-gold-java.json --study.pilot.results-dir=$out"
done_already() { ls "$out"/java-*"$1"*.json >/dev/null 2>&1; }
# LOCAL_20B=1 runs gpt-oss-20b on this computer with Ollama (no daily limit; needs at least 16 GB of memory).
models="openai/gpt-oss-20b qwen/qwen3.8-27b openai/gpt-oss-120b"
if [ "${LOCAL_20B:-0}" = 1 ]; then
  models="qwen/qwen3.8-27b openai/gpt-oss-120b"
fi
for model in $models; do
  if done_already "${model#*/}"; then echo "== $model already done, skipping"; continue; fi
  echo "== $model (about 25 minutes on the free Groq plan)"
  OPENAI_MODEL=$model mvn -q -Popenai spring-boot:run -Dspring-boot.run.profiles=pilot -Dspring-boot.run.arguments="$args" ||
    { echo "== $model not finished. Its answers so far are saved."; unfinished=1; }
done
if [ "${LOCAL_20B:-0}" = 1 ] && ! done_already gpt-oss_20b; then
  echo "== gpt-oss:20b (local)"
  ollama pull gpt-oss:20b
  OLLAMA_MODEL=gpt-oss:20b mvn -q spring-boot:run -Dspring-boot.run.profiles=pilot -Dspring-boot.run.arguments="$args --study.pilot.pause-ms=0" ||
    { echo "== local gpt-oss:20b did not finish. Its answers so far are saved."; unfinished=1; }
fi
if done_already qwen2.5-coder; then
  echo "== qwen2.5-coder:7b already done, skipping"
else
  echo "== qwen2.5-coder:7b (local)"
  OLLAMA_MODEL=qwen2.5-coder:7b mvn -q spring-boot:run -Dspring-boot.run.profiles=pilot -Dspring-boot.run.arguments="$args --study.pilot.pause-ms=0" ||
    { echo "== the local model did not finish. Its answers so far are saved."; unfinished=1; }
fi
if [ "$unfinished" -ne 0 ]; then
  echo "Not finished. Run the same command again later (the Groq daily limit needs about a day)."
  exit 1
fi
python3 scripts/plot_results.py "$out"
python3 scripts/fill_paper.py "$paper" "$out"
