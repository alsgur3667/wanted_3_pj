# 서버 운영 — 부트캠프 GPU 서버

작성일: 2026-10-19 · 범위: **인프라 1차**(자리 · 운영 도구). 모델 다운로드와 실행은 «모델 서빙 연결» 마일스톤에서 한다.
관련 이슈: #4(현황) · #5(배치 규칙) · #6(운영 도구) · #7(compose 골격)

## 한눈에 보기

```
로컬 PC (이 저장소)                                       서버 wanted-server (공용)
server/compose.yml · .env.example ──ops.py push(ssh)──▶ ~/WantedPotenUp/team/Oct-Proj-minhyuk-junho/
server/ops.py (status · up · down · logs · pull · tunnel)   ├── server/   배포본 (직접 고치지 않음)
                                                           │   ├── DEPLOYED  마지막 배포 커밋 · 보낸 사람 · 시각
localhost:82xx ◀──────ops.py tunnel(ssh -L)────────────── │   └── .env      서버에만 있음
                                                           ├── models/   모델 캐시 (배포해도 안 지움)
                                                           └── logs/
```

- **서버에는 git이 없다.** 이 저장소의 `server/`가 원본이다. 고칠 때는 로컬에서 고쳐 PR로 올리고, 병합된 `main`을 `ops.py push`로 보낸다.
- 서비스는 compose 프로젝트 `oct3`, 컨테이너 이름 `oct3-<서비스>`로만 다룬다.

## 서버 현황 (2026-10-19 확인, #4)

| 항목 | 상태 |
|---|---|
| GPU 0 (RTX 4090 24GB) | 다른 작업(수업용 vLLM 등)이 약 20GB 사용. **쓰지 않는다** |
| GPU 1 (RTX 4090 24GB) | 다른 사용자의 학습 작업이 약 5GB 사용. 남은 약 19GB를 쓴다 |
| Docker | 29.7, Compose v5.5, NVIDIA Container Toolkit(CDI) 있음 |
| 이미지 | `vllm/vllm-openai:latest`(vLLM 0.31.0) 이미 있음 |
| 자원 | 디스크 여유 1.1TB, 메모리 62GB, CPU 32코어 |

## 배치 규칙 (#5)

### 포트 (예약)

모든 포트는 서버의 `127.0.0.1`에만 연다. vLLM에는 인증이 없어서, 서버 밖에서 바로 닿지 않게 한다. 로컬에서는 `ops.py tunnel`로 붙는다.

| 서비스 | 컨테이너 | 포트 | 모델(팀 결정, [devlog 10-16](devlog/2026-10-16.md)) |
|---|---|---|---|
| `gateway` | `oct3-gateway` | 8210 | 모델 아님. 호스트가 붙는 자리. 모델 호출을 `logs/gateway.db`에 기록하고 `llm`으로 넘긴다(10/23, [설계](superpowers/specs/2026-10-23-server-host-dashboard-design.md)) |
| `llm` | `oct3-llm` | 8211(직결, 디버깅용) | Qwen/Qwen3-8B |
| `vision` | `oct3-vision` | 8215 | Qwen/Qwen3-VL-8B-Instruct |
| `embed` | `oct3-embed` | 8220 | nlpai-lab/KURE-v1 |
| `stt` | `oct3-stt` | 8230 | Systran/faster-whisper-large-v3 |

서버에서 이미 쓰는 포트: 22 · 3000 · 5432 · 6543 · 8000 · 8010~8041 · 8100 · 8111 · 9000~9004. 82xx는 비어 있었다.

### GPU

- `OCT3_GPU=1`(서버 `.env`). GPU 0은 쓰지 않는다.
- vLLM은 켜는 순간 정해 둔 비율(`*_GPU_UTIL`, 24GB 기준)만큼 메모리를 미리 잡는다. 쓰지 않는 서비스는 켜 두지 않는다.
- **네 모델을 원본 크기로 동시에 올리면 약 40GB로, GPU 1 여유(약 19GB)를 넘는다.** 다음 중 하나를 «모델 서빙 연결»에서 정한다.

| 방법 | 내용 | 걸리는 점 |
|---|---|---|
| 양자화 | LLM · 이미지 모델을 4비트(AWQ 등)로 줄여 함께 올린다 | 품질 · 도구 호출 안정성을 다시 확인해야 한다 |
| 필요할 때만 켜기 | 색인할 때는 embed · stt · vision, 대화할 때는 llm만 켠다 | 바꿀 때마다 모델을 다시 올리는 시간(수십 초~수 분) |
| 시간 나눠 쓰기 | 다른 사용자와 GPU 사용 시간을 정한다 | 사람 사이 조율이 필요하다 |

### 비밀값

- API 키 · 토큰은 서버의 `server/.env`에만 쓴다. 저장소와 배포 묶음에는 들어가지 않는다(`.gitignore` · `ops.py`가 뺀다).
- 처음 배포하면 `.env.example`이 `.env`로 복사된다. 이후 배포는 `.env`를 덮어쓰지 않는다.

### 공용 서버 수칙

- 다른 사람의 컨테이너 · GPU 작업을 멈추거나 지우지 않는다. `ops.py`도 `oct3-` 밖은 읽기만 한다.
- `docker system prune` 같은 서버 전체 정리 명령을 쓰지 않는다.
- GPU를 크게 쓰기 전에 `ops.py status`로 다른 작업을 확인한다.

## 운영 도구 `server/ops.py` (#6)

로컬 PC에서 실행한다. Python 3.10 이상, 추가 패키지 없음. ssh 키로 `wanted-server`에 접속할 수 있어야 한다(접속 이름은 환경변수 `OCT3_SSH_HOST`로 바꾼다).

| 명령 | 하는 일 | 서버 변경 |
|---|---|---|
| `python server/ops.py status` | 우리 컨테이너, 정의된 서비스, GPU 사용량, 마지막 배포 | 없음 |
| `python server/ops.py status --all` | 서버 전체 컨테이너(읽기만) | 없음 |
| `python server/ops.py up <서비스>` | 서비스 켜기. 늘 `--build` 로 띄워 `push` 로 바뀐 코드가 이미지에 들어간다(바뀐 것이 없으면 캐시로 바로 끝난다) | 있음 |
| `python server/ops.py down [<서비스>]` | 서비스 끄기(이름이 없으면 우리 것 전부) | 있음 |
| `python server/ops.py restart <서비스>` | 다시 띄우기 | 있음 |
| `python server/ops.py logs <서비스> -n 200` | 최근 로그 | 없음 |
| `python server/ops.py push` | `server/`를 보내고 `DEPLOYED`에 기록. `.env` · `models/` · `logs/` 보존, 직전 판은 `server.prev/`로 남김 | 있음 |
| `python server/ops.py pull <팀 폴더 안 경로> -o <로컬 폴더>` | 서버 파일을 가져온다(`.env`와 팀 폴더 밖은 막음) | 없음 |
| `python server/ops.py tunnel <서비스>` | 내 PC `localhost:<포트>` → 서버 서비스. Ctrl+C로 끊는다 | 없음 |
| `python server/ops.py fetch <owner/name> [--revision R]` | 모델을 팀 폴더 `models/`에 받는다. Hugging Face에서 크기를 먼저 알려 주고, 서버 디스크 여유가 모자라면 받지 않는다. 고정한 vLLM 이미지 안의 `hf download`를 임시 컨테이너(`oct3-fetch`)로 돌려 서버에 새 프로그램을 깔지 않는다 | 있음 |
| `python server/ops.py models` | 받아 둔 모델과 크기 | 없음 |
| `python server/ops.py watchdog install \| remove \| status` | 감시 cron 줄을 넣고 빼고 본다. 표식(`# oct3-watchdog`)이 붙은 우리 줄만 다룬다 | install · remove 있음 |
| `python server/ops.py monitor install \| remove \| status` | GPU · RAM 기록 cron 줄을 넣고 빼고 본다. 표식(`# oct3-monitor`)이 붙은 우리 줄만 다룬다 | install · remove 있음 |
| `python server/ops.py monitor report [--days 7] [--no-open]` | 기록을 받아 `server_pull/monitor/report.html`을 만들고 브라우저로 연다. 원본(`gpu.jsonl` · `alerts.log`)도 같은 폴더에 남긴다 | 없음 |

- 모든 명령에 `--dry-run`을 붙이면 실행하지 않고 보낼 명령만 보여 준다.
- `push`는 두 가지를 막는다: `server/`에 커밋하지 않은 변경이 있을 때, 지금 커밋이 `origin/main`과 다를 때. 병합 전 시험 배포는 `--allow-unmerged`로만 한다.
- 시험: `python -m pytest server/tests` (ssh를 부르지 않고 명령 조립 · 보호 규칙만 검사한다)

## 감시 (#16)

공용 Docker라 다른 사람이 `oct3-` 컨테이너를 멈출 수 있다. `server/watchdog.sh`가 `server/ALWAYS_ON`에 적힌 서비스만 10분마다 확인해, 꺼져 있으면 다시 띄우고 `logs/watchdog.log`에 남긴다.

1. 늘 켜 둘 서비스 이름을 `server/ALWAYS_ON`에 적는다(지금은 비어 있다).
2. `python server/ops.py push`로 보낸다.
3. `python server/ops.py watchdog install`로 cron에 등록한다. 끌 때는 `watchdog remove`.

다시 띄울 때는 GPU 여유를 확인하지 않는다(원래 켜져 있던 것을 되돌리는 것이라서다). 실패하면 로그에 남는다.

## 기록 · 경고 (모니터링)

공용 GPU라 여유 메모리가 시간에 따라 바뀐다. 한 번 본 값으로 운영 모드를 정하지 않으려고, `server/monitor.sh`가 10분마다 한 줄씩 남긴다.

| 남기는 것 | 위치 |
|---|---|
| GPU별 사용 · 여유 · 사용률, GPU를 쓰는 프로세스(pid · 메모리만, 이름 · 명령은 남기지 않음), 서버 RAM 가용, 우리 컨테이너 상태 | `logs/gpu-YYYY-MM.jsonl`(한 줄에 JSON 하나, 두 달 넘은 파일은 지움) |
| 지켜보는 GPU(`.env`의 `OCT3_GPU`)의 여유가 `MONITOR_MIN_FREE_MIB`(기본 14000) 아래일 때 경고 한 줄 | `logs/monitor-alerts.log` |

1. `python server/ops.py push`로 보낸다.
2. `python server/ops.py monitor install`로 cron에 등록한다. 끌 때는 `monitor remove`.
3. 볼 때는 내 PC에서 `python server/ops.py monitor report`. 시간대별 최소 · 평균 여유와 최근 경고가 나온다.

기록만 하고 컨테이너 · GPU는 바꾸지 않는다. 경고가 떠도 운영 모드는 사람이 바꾼다. 문제가 보이면 에이전트에게 «모니터 확인해 줘»라고 하면, 같은 원본 파일(`server_pull/monitor/`)을 읽어 원인을 본다.

## 호출 기록

모델 호출은 한 번에 한 줄씩 `logs/gateway.db` 의 `calls` 표에 쌓이고, 운영 대시보드가 이 표를 읽는다. 30일이 지난 줄은 게이트웨이가 지운다(`GATEWAY_KEEP_DAYS`).

| 호출 | 누가 남기나 | 남는 값 |
|---|---|---|
| 서버 LLM | 게이트웨이가 중계하면서 | 누가 · 직무 · 작업 · 대화 · 모델 · 입력/출력 토큰 · 첫 응답 · 전체 시간 · 성공/실패 · 보낸 마지막 메시지와 답 앞 500자(#188: 도구 결과면 «[도구 결과 이름]», 도구만 불렀으면 «[도구 호출] 이름(넘긴 값)») |
| OpenAI 로 바로 간 LLM | 호스트가 `POST /log` 로 보냄(#162) | 위와 같다 |
| STT(받아쓰기) | 호스트가 녹음 조각마다 `POST /log` 로 보냄(#187) | 누가 · 직무 · 대화 · 모델 · 조각 길이(`audio_sec`, 초) · 시간 · 성공/실패. 녹음과 받아쓴 글은 남기지 않는다 |
| 임베딩 | 호스트가 서버에 보낼 때마다 `POST /log` 로 보냄(#187) | 누가 · 직무 · 대화 · 모델 · 입력 토큰 · 시간 · 성공/실패 · 넣은 글 앞 500자 |

- 호스트가 보내는 기록은 `host/.env` 의 `CALL_LOG_URL`(내 PC 는 게이트웨이 터널 `http://127.0.0.1:8210`, 서버 호스트는 compose 가 넣는다)이 있어야 간다. 못 보내면 호스트 DB 옆 `call-outbox.jsonl` 에 모아 두었다가 다음 호출 · 켤 때 · 5분마다 다시 보낸다.
- **경로 기록**(#188): 호스트(로컬 · 서버)가 턴마다 한 줄을 `POST /turns` 로 보내 같은 DB 의 `turns` 표에 쌓는다. 의도 · 거친 단계 · 모델 호출 수 · 결과와, 도구마다 이름 · 승인 · 성공 · 넘긴 값 · 결과 앞 500자가 들어간다. 사람 말도 앞 500자만. 키 · 토큰 · 비밀번호 모양은 호스트와 게이트웨이 둘 다 «[가림]»으로 바꾼다. 못 보내면 `turn-outbox.jsonl` 에 모았다가 다시 보낸다. 파일 정리기 기록(어떤 파일을 어디로 옮겼나)은 보내지 않는다.
- 운영 대시보드(8240)에서 본다(#189): «호출과 토큰»은 종류(LLM · STT · 임베딩)로 거르고 묶는다. 개요의 호출 · 토큰 · 응답 시간 수치는 LLM 만 센다. «대화»는 턴마다 의도 · 단계 · 도구(넘긴 값 · 결과)와 그 턴의 모델 호출을 시간 순으로 보인다(로컬 · 서버 호스트 모두). «받아쓰기»에 날짜별 사용량, «시스템»에 서버 호스트 요청 기록(오류만 거르기)이 있다.
- 호스트 기록 파일(경로 기록 `host-trace.jsonl` · 요청 기록 `host-requests.jsonl` · 로컬 정리 요약 `local-summaries.jsonl`)도 30일이 지난 줄은 켤 때와 200줄을 쓸 때마다 지운다.

## 지금 보기 — 대시보드 터널 · GPU 지금 페이지 (내 PC)

위 기록은 10분마다 남아서 "지금 GPU가 비어 있나"를 바로 알기 어렵다. 서버를 켜기 전에 내 PC 브라우저 탭 두 개로 바로 확인한다.

| 주소 | 보이는 것 | 얼마나 최신인가 |
|---|---|---|
| `http://localhost:8240` | 운영 대시보드(호출 · 토큰 · 시나리오 · 시스템) | 개요 탭 30초마다. GPU 칸은 위 10분 기록 |
| `http://localhost:8241` | GPU 지금: GPU마다 사용 중 · 비어 있음, 메모리 · 사용률, 쓰는 프로세스가 우리 컨테이너(`oct3-*`)인지 다른 프로세스인지, 켜진 우리 컨테이너 | 10초마다 ssh로 `nvidia-smi`를 읽는다 |

- 서버에는 아무것도 바꾸지 않는다. 읽기만 한다.
- 서버는 모두 `wanted` 계정이라 누가 쓰는지 사람 이름은 모른다. 우리 것이 아니면 #97 마지막 댓글을 본다.
- "사용 중"은 메모리 300MiB 이상이거나 사용률 5% 이상이다(빈 GPU도 80MiB 남짓 잡혀 있다).
- 필요한 것: ssh 키로 `wanted-server` 접속(접속 이름은 `OCT3_SSH_HOST`), Python 3.10 이상. 우리 GPU 번호는 `OCT3_GPU`(기본 1).

### 한 번만 보기

```bash
python server/gpu_now.py          # localhost:8241, 끄기는 Ctrl+C
python server/ops.py tunnel dashboard   # localhost:8240, 끄기는 Ctrl+C
```

### 늘 켜 두기 (윈도우)

`server/pc-watch.ps1`이 두 가지를 창 없이 켜 둔다. 터널이 끊기면 10초 뒤 다시 붙고, 연결 · 끊김은 `server/pc-watch.log`에 남는다(커밋하지 않음). PowerShell에서 저장소 폴더를 열고 한 번 등록한다.

```powershell
$p = (Resolve-Path server\pc-watch.ps1).Path
Register-ScheduledTask -TaskName "oct3-pc-watch" -Action (New-ScheduledTaskAction -Execute "$env:WINDIR\System32\WindowsPowerShell\v1.0\powershell.exe" -Argument "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$p`"" -WorkingDirectory (Split-Path $p)) -Trigger (New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME") -Settings (New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -Hidden)
Start-ScheduledTask -TaskName "oct3-pc-watch"
```

- 끄기: `Unregister-ScheduledTask -TaskName oct3-pc-watch`. 이미 떠 있는 `pythonw`(GPU 지금)는 작업 관리자에서 끈다.
- 안 열리면 `server/pc-watch.log`부터 본다. "pythonw.exe 를 찾지 못해"가 있으면 Python 설치 폴더를 PATH에 넣는다.
- 스크립트를 `AppData` 아래에 두지 않는다. Claude 데스크톱 앱이 `AppData`에 쓴 파일은 앱 전용 폴더로 옮겨져 작업 스케줄러에서 보이지 않는다(10/28, 결과 코드 0x8007010B). 저장소 안 `server/pc-watch.ps1`을 그대로 가리키면 된다.

## compose 골격 (#7)

[server/compose.yml](../server/compose.yml)에 네 서비스를 **정의만** 했다. 모두 `profiles`로 기본 꺼져 있어, `docker compose up`만으로는 아무것도 뜨지 않는다.

- 공통: 네트워크 `oct3-net`, 재시작 `unless-stopped`, 로그 10MB × 3개 제한, GPU `OCT3_GPU`번, 모델 캐시 `../models`
- 실행 인자(메모리 비율 · 문맥 길이 · 도구 호출 형식)는 자리 표시다. 아직 실행해 보지 않았다.
- `stt`는 faster-whisper 형식이라 vLLM으로 띄울 수 없다. 이미지는 후보만 적었고 «모델 서빙 연결»에서 고른다.

## 다음 (모델 서빙 연결)

1. GPU 운영 방식(위 표) 결정
2. 모델 내려받기(`models/`) → 서비스별 실행 인자 확정 → 하나씩 켜서 `/v1/models` 확인
3. `ops.py tunnel llm`으로 로컬 호스트(`OPENAI_BASE_URL`) 연결 확인(#8)
4. 서비스가 상주하면 감시(꺼지면 다시 띄우기) · 로그 정리 추가
