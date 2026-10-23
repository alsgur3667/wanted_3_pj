#!/usr/bin/env bash
# GPU 0에서 범용 기획서 파이프라인을 돌린다(로컬 전용 시험).
#   bash run_gpu0.sh            점검만(GPU 0 여유 확인)
#   bash run_gpu0.sh go [사례]  점검 → 모델 올리기 → 터널 → 사례(기본 all, 쉼표로 여러 개) → 모델 내리기 · 터널 닫기
# 서버 .env(OCT3_GPU=1)는 고치지 않고, 켜는 명령 앞에 OCT3_GPU=0 을 붙인다.
# GPU 0의 다른 컨테이너(vllm-exercise 등)는 이 스크립트가 건드리지 않는다. 비어 있을 때만 진행한다.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
NEED_MIB=${NEED_MIB:-22000}   # 30B-A3B AWQ · 문맥 28,672토큰 실측 약 21.9GB
MODEL=${MODEL:-stelterlab/Qwen3-30B-A3B-Instruct-2507-AWQ}   # 다른 모델: MODEL='이름 --trust-remote-code' 처럼 옵션을 붙여도 된다
SV='~/WantedPotenUp/team/Oct-Proj-minhyuk-junho/server'

free=$(ssh -o BatchMode=yes wanted-server "nvidia-smi -i 0 --query-gpu=memory.free --format=csv,noheader,nounits" | tr -d ' ')
apps=$(ssh -o BatchMode=yes wanted-server "nvidia-smi -i 0 --query-compute-apps=pid,used_memory --format=csv,noheader" || true)
echo "GPU 0 여유 ${free}MiB (필요 ${NEED_MIB}MiB)"; [ -n "$apps" ] && echo "GPU 0 사용 중인 프로세스: $apps"
if [ "$free" -lt "$NEED_MIB" ]; then echo "GPU 0 자리가 모자라 진행하지 않는다"; exit 3; fi
# 10/22 16:25 GPU 두 장 동시 최대 부하 직후 서버가 꺼졌다(전원 추정). GPU 1이 바쁘면 시작하지 않는다
util1=$(ssh -o BatchMode=yes wanted-server "nvidia-smi -i 1 --query-gpu=utilization.gpu --format=csv,noheader,nounits" | tr -d ' ')
echo "GPU 1 사용률 ${util1}%"
if [ "${util1:-0}" -gt 50 ] && [ "${FORCE:-}" != 1 ]; then echo "GPU 1이 바빠 진행하지 않는다(FORCE=1 로 무시)"; exit 4; fi
[ "${1:-}" = go ] || { echo "점검만 했다. 돌리려면: bash run_gpu0.sh go"; exit 0; }

ssh -o BatchMode=yes wanted-server "cd $SV && OCT3_GPU=0 LLM_MODEL=\"$MODEL\" LLM_GPU_UTIL=${UTIL:-0.90} LLM_MAX_LEN=${MAXLEN:-28672} docker compose -p oct3 --profile llm up -d llm"
for i in $(seq 1 180); do                          # 처음 받는 모델은 내려받기까지 기다린다(최대 30분)
  ssh -o BatchMode=yes wanted-server "curl -sf 127.0.0.1:8210/v1/models >/dev/null" && { echo "모델 준비됨"; break; }
  sleep 10
done
PIDF="$HERE/.tunnel.pid"
( while :; do                                       # 터널이 끊기면 3초 뒤 다시 잇는다
    ssh -o BatchMode=yes -o ExitOnForwardFailure=yes -o ServerAliveInterval=15 -o ServerAliveCountMax=4 -N -L 8210:127.0.0.1:8210 wanted-server &
    echo $! > "$PIDF"; wait $!; sleep 3
  done ) &
TUNNEL=$!
trap 'kill $TUNNEL 2>/dev/null; kill $(cat "$PIDF" 2>/dev/null) 2>/dev/null; rm -f "$PIDF"; ssh -o BatchMode=yes wanted-server "cd '"$SV"' && docker compose -p oct3 --profile llm stop llm && docker compose -p oct3 --profile llm rm -f llm" >/dev/null 2>&1; echo "모델 내림 · 터널 닫음"' EXIT
sleep 3
cd "$HERE" && python planner.py ${RUN_ARGS:-"${2:-all}"}
