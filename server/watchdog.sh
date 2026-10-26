#!/bin/sh
# 감시 — server/ALWAYS_ON 에 적힌 oct3 서비스가 꺼져 있으면 다시 띄운다(#16).
# cron 이 10분마다 부른다(ops.py watchdog install). 공용 Docker 라 다른 사람이 멈출 수 있어서 둔다.
# 우리 서비스 이름(gateway · llm · vision · embed · stt)만 다루고, 다른 이름은 무시한다.
# 다시 띄울 때는 GPU 여유를 확인하지 않는다 — 원래 켜져 있던 것을 되돌리는 것이라서다. 실패하면 로그에 남는다.
ROOT="${OCT3_ROOT:-$HOME/WantedPotenUp/team/Oct-Proj-minhyuk-junho}"
LIST="$ROOT/server/ALWAYS_ON"
LOG="$ROOT/logs/watchdog.log"
[ -f "$LIST" ] || exit 0
now() { date '+%Y-%m-%d %H:%M:%S'; }

grep -v '^[[:space:]]*#' "$LIST" | while read -r svc; do
  [ -z "$svc" ] && continue
  case "$svc" in
    gateway|llm|vision|embed|stt) ;;
    *) echo "$(now) 무시: 우리 서비스 이름이 아님 — $svc" >> "$LOG"; continue;;
  esac
  state=$(docker inspect -f '{{.State.Running}}' "oct3-$svc" 2>/dev/null)
  if [ "$state" != "true" ]; then
    if (cd "$ROOT/server" && docker compose -p oct3 --profile "$svc" up -d "$svc") >/dev/null 2>&1; then
      echo "$(now) 다시 띄움: oct3-$svc (이전 상태: ${state:-없음})" >> "$LOG"
    else
      echo "$(now) 다시 띄우기 실패: oct3-$svc — ops.py logs $svc 로 확인" >> "$LOG"
    fi
  fi
done
