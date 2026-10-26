#!/bin/sh
# 기록 — GPU · 서버 RAM · 우리 컨테이너 상태를 10분마다 한 줄(JSON)씩 logs/gpu-YYYY-MM.jsonl 에 쌓는다.
# cron 이 부른다(ops.py monitor install). 보는 쪽은 내 PC 의 ops.py monitor report.
# 기록만 한다. 컨테이너 · GPU 를 바꾸지 않는다.
# 다른 사람의 GPU 프로세스는 pid · 메모리만 남긴다(이름 · 명령은 남기지 않음).
# 지켜보는 GPU(.env 의 OCT3_GPU, 기본 1)의 여유가 MONITOR_MIN_FREE_MIB(기본 14000) 아래면
# logs/monitor-alerts.log 에 경고 한 줄을 남긴다. 알리기만 하고 운영 모드는 바꾸지 않는다.
ROOT="${OCT3_ROOT:-$HOME/WantedPotenUp/team/Oct-Proj-minhyuk-junho}"
LOGS="$ROOT/logs"
MEMINFO="${OCT3_MEMINFO:-/proc/meminfo}"
mkdir -p "$LOGS"

env_value() {   # .env 를 실행하지 않고 글자로만 읽는다
  v=$(sed -n "s/^$1=//p" "$ROOT/server/.env" 2>/dev/null | tail -1)
  [ -n "$v" ] && echo "$v" || echo "$2"
}
GPU=$(env_value OCT3_GPU 1)
MIN_FREE=$(env_value MONITOR_MIN_FREE_MIB 14000)

TS=$(date '+%Y-%m-%dT%H:%M:%S%z' | sed 's/\([0-9][0-9]\)$/:\1/')
# 전력(W) · 온도(°C)도 남긴다(10/22 GPU 두 장 동시 최대 부하 직후 서버가 꺼짐). 값이 없으면([N/A]) null
GPUS_CSV=$(nvidia-smi --query-gpu=index,uuid,memory.used,memory.free,memory.total,utilization.gpu,power.draw,temperature.gpu \
  --format=csv,noheader,nounits 2>/dev/null)
APPS_CSV=$(nvidia-smi --query-compute-apps=gpu_uuid,pid,used_memory --format=csv,noheader,nounits 2>/dev/null)

gpus=$(printf '%s\n' "$GPUS_CSV" | awk -F', *' '
  function num(v) { return (v ~ /^[0-9]+(\.[0-9]+)?$/) ? v : "null" }
  NF>=6 {
  printf "%s{\"i\":%d,\"uuid\":\"%s\",\"used\":%d,\"free\":%d,\"total\":%d,\"util\":%d,\"power_w\":%s,\"temp_c\":%s}", \
    (n++ ? "," : ""), $1, $2, $3, $4, $5, $6, num($7), num($8) }')
procs=$(printf '%s\n' "$APPS_CSV" | awk -F', *' 'NF>=3 {
  printf "%s{\"uuid\":\"%s\",\"pid\":%d,\"mib\":%d}", (n++ ? "," : ""), $1, $2, $3 }')
ram=$(awk '/^MemTotal:/ {t=$2} /^MemAvailable:/ {a=$2}
  END { printf "{\"total_mib\":%d,\"avail_mib\":%d}", t/1024, a/1024 }' "$MEMINFO")
oct3=$(docker ps -a --filter name=^oct3- --format '{{.Names}}={{.State}}' 2>/dev/null | awk -F= 'NF==2 {
  printf "%s\"%s\":\"%s\"", (n++ ? "," : ""), $1, $2 }')

echo "{\"ts\":\"$TS\",\"gpus\":[$gpus],\"procs\":[$procs],\"ram\":$ram,\"oct3\":{$oct3}}" \
  >> "$LOGS/gpu-$(date '+%Y-%m').jsonl"

FREE=$(printf '%s\n' "$GPUS_CSV" | awk -F', *' -v g="$GPU" '$1==g {print $4}')
if [ -n "$FREE" ] && [ "$FREE" -lt "$MIN_FREE" ]; then
  echo "$(date '+%Y-%m-%d %H:%M:%S') 경고: GPU $GPU 여유 ${FREE}MiB < 기준 ${MIN_FREE}MiB — 운영 모드 점검 필요(ops.py status)" \
    >> "$LOGS/monitor-alerts.log"
fi

# 두 달(62일) 넘은 기록 파일만 지운다
find "$LOGS" -maxdepth 1 -name 'gpu-*.jsonl' -mtime +62 -delete 2>/dev/null
exit 0
