#!/bin/sh
# Machine samples every 15 s until OUT_DIR/stop exists: load, container CPU/RAM, GPU, loaded Ollama models.
# Usage: sample.sh OUT_DIR OLLAMA_URL
OUT=$1; OLLAMA=$2
while [ ! -f "$OUT/stop" ]; do
  {
    printf '{"t":%s,"load":%s,' "$(date +%s)" "$(cut -d' ' -f1 /proc/loadavg)"
    printf '"mem_avail_mb":%s,' "$(awk '/MemAvailable/ {print int($2/1024)}' /proc/meminfo)"
    printf '"gpu":"%s",' "$(nvidia-smi --query-gpu=utilization.gpu,memory.used,temperature.gpu --format=csv,noheader,nounits | tr -d ' ')"
    printf '"containers":"%s",' "$(docker stats --no-stream --format '{{.Name}}={{.CPUPerc}}/{{.MemUsage}}' | tr '\n' ';')"
    printf '"ollama":%s}\n' "$(curl -s -m 5 "$OLLAMA/api/ps" || echo null)"
  } >> "$OUT/machine.jsonl"
  sleep 15
done
