---
name: meeting-notes
description: Use when a team member shares one or more Alt meeting-note links (altalt.io/note/…) and asks to record them in this repository — «회의록 정리», «회의록 만들어 줘», «/meeting-notes <링크>». Writes docs/meetings/ minutes from the Alt AI summary.
---

# meeting-notes — Alt 노트를 회의록으로

팀 회의 · 강사 피드백을 Alt로 녹음 · 요약했으면, 그 공유 링크만으로 `docs/meetings/`에 회의록을 남긴다. 변환 · 파일 이름 · 목록 갱신 · 원문 대조는 스크립트가 한다. 직접 손으로 옮기지 않는다.

## 부르는 법

- Claude Code: `/meeting-notes <Alt 링크> [<링크> …]`
- Codex · 말로: «회의록 정리해 줘 <링크>»

날짜 · 시각 · 종류는 Alt 노트 제목(`2026.10.21-15시_피드백`)에서 읽는다. 그래서 링크만 있으면 된다.

## 순서

1. 먼저 모의 실행으로 결과를 본다. 파일은 쓰지 않는다.
   ```bash
   uv run --no-project --with playwright --with markdownify --with beautifulsoup4 python scripts/alt_minutes.py --dry-run <링크…>
   ```
2. 브랜치를 확인한다. `main`이면 출력에 나온 날짜 중 가장 이른 날로 `docs/meetings-<MMDD>` 브랜치를 만든다.
3. `--dry-run`을 빼고 같은 링크로 실행한다. 스크립트는 원문과 일치하는 노트만 쓰고, 나머지는 줄마다 이유를 출력한다.
4. 실제 실행 출력을 아래 표와 맞춰 본다(페이지를 다시 받으므로 모의 실행과 다를 수 있다).
5. 보고: 만든 파일 · 주제 · 대조 결과 · 쓰지 않은 것과 이유를 표로 보여 준다. 커밋 · push · PR은 사용자가 요청할 때만 한다.

| 출력 | 할 일 |
|---|---|
| `… · 원문과 일치` | 끝. 보고 표에 넣는다 |
| `쓰지 않음: … · 원문과 다름 — 직접 확인 필요` | 그 링크를 사용자에게 알린다. 손으로 고쳐 맞추지 않는다. 사용자가 Alt 원문을 보고 괜찮다고 하면 그 링크만 `--force`로 다시 실행한다 |
| `건너뜀(이미 있음)` | 덮어쓰지 않는다. 다시 만들지 물어보고, 원하면 `--force`. README 목록 줄은 그대로 남으니 주제가 바뀌었으면 그 줄을 고친다 |
| `오류: 노트 제목에서 … 읽지 못했다` | 스크립트는 날짜를 따로 받지 않는다. 사용자에게 Alt 노트 제목을 `YYYY.MM.DD-HH시_종류`(예: `2026.10.21-15시_피드백`)로 바꿔 달라고 하고, 바뀌면 다시 실행한다 |
| `오류: Alt 노트 공유 링크가 아니다` | 링크가 `https://altalt.io/note/<id>` 꼴인지 사용자에게 확인한다 |
| `오류: 요약 영역을 찾지 못했다` | Alt 페이지 구조가 바뀐 것이다. 스크립트 문제로 보고하고 멈춘다 |

## 회의록에 지킬 것

- 본문은 **Alt AI 요약 문장 그대로**다. 다시 요약하거나 다듬지 않는다(스크립트가 형식만 정리한다).
- 화자는 Alt 표기(화자 00 · 01)를 그대로 둔다. 이름을 추측해 붙이지 않는다.
- 녹음 · 전사 전문은 저장소에 넣지 않는다. 회의록 맨 위의 Alt 링크로만 잇는다(PRD 7절).

시험: `uv run --no-project --with pytest --with markdownify --with beautifulsoup4 python -m pytest scripts/tests/test_alt_minutes.py`
