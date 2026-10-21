# AGENTS.md — AI 도구 작업 규칙

이 저장소에서 AI 코딩 도구(Claude Code · Codex)가 따르는 규칙이다. **규칙은 이 파일 한 곳에만 쓴다.**
`CLAUDE.md`는 이 파일을 불러오는 한 줄(`@AGENTS.md`)만 둔다. Claude Code는 그 줄을 보고 이 파일 내용을 자동으로 읽고, Codex는 이 파일을 직접 읽는다.

## 먼저 볼 것

- [README.md](README.md) — 프로젝트 소개
- [docs/architecture.md](docs/architecture.md) — 시스템 아키텍처
- [docs/devlog/](docs/devlog/) · [docs/retro/](docs/retro/) — 날짜별 개발 기록과 회고

## 작업 단계

작업을 아래 단계로 나눠 진행하고, 답변에서 지금 어느 단계인지 밝힌다. 각 단계를 시작하기 전에 해당 Skill을 연다.

| 단계 | Skill | 내용 |
|---|---|---|
| 1. 기획 | `brainstorming` | 무엇을 왜 만드는지, 범위와 제외할 것을 먼저 합의한다 |
| 2. 계획 | `writing-plans` | 작업을 나누고 순서와 검증 방법을 정한다 |
| 3. 구현 | `executing-plans` · `subagent-driven-development` · `test-driven-development` | 계획대로 한 단계씩 진행한다. 코드는 테스트를 먼저 쓴다 |
| 버그 · 이상 동작 | `systematic-debugging` | 원인을 확인한 뒤에 고친다 |
| 4. 완료 전 확인 | `verification-before-completion` | 검사 · 실행 결과를 확인한 뒤에만 «됐다»고 쓴다 |
| 5. 리뷰 · 마무리 | `requesting-code-review` · `receiving-code-review` · `finishing-a-development-branch` | 리뷰를 요청하고, 받은 리뷰를 따져 본 뒤 반영하고, PR로 마무리한다 |

- 한두 줄 고치는 작은 작업은 1 · 2단계를 답변 안에서 짧게 끝낸다.
- 여러 파일에 걸치거나 단계가 여럿인 작업은 1 · 2단계를 건너뛰지 않는다.
- 작업을 마치고 보고할 때 이번에 연 Skill을 한 줄로 밝힌다.

## Skill 목록

원본은 [skills/](skills/)에 있고, 도구가 자동으로 찾는 사본은 `.claude/skills/`(Claude Code)와 `.agents/skills/`(Codex)에 있다. 사용법은 [skills/README.md](skills/README.md)를 본다.

| 묶음 | Skill | 언제 |
|---|---|---|
| 작업 흐름 (superpowers) | `using-superpowers` 외 14개 | 위 «작업 단계» 표대로. 작업 폴더 분리는 `using-git-worktrees`, 병렬 작업은 `dispatching-parallel-agents` |
| 문서 | `plain-docs` | README · `docs/` · PR 본문 · 이슈를 쓰거나 고칠 때 |
| 화면 확인 | `webapp-testing` | Flutter 웹 빌드나 FastAPI `/docs` 화면을 브라우저로 열어 확인할 때 |
| 진행 기록 | `github-tracking` · `milestone-changelog` | 이슈 · 마일스톤 · 프로젝트 보드를 다룰 때, 마일스톤을 닫으며 `CHANGELOG.md`를 쓸 때 |
| 일일 기록 | `daily-record` | «일일 작업 정리» · «회고 정리» · «오늘 마무리» — 공용 템플릿으로 `docs/devlog/` · `docs/retro/`에 그날 기록을 쓸 때 |
| 회의록 | `meeting-notes` | Alt 노트 링크로 «회의록 정리» · `/meeting-notes <링크>` — `docs/meetings/`에 회의록을 쓸 때 |
| 답변 형식 | `i-have-adhd` | 아래 «답변 형식» 스위치를 따른다 |

## 답변 형식

- i-have-adhd: 요청 시

위 줄이 `요청 시`이면 사용자가 그 대화에서 「adhd 모드」라고 말했을 때만 `i-have-adhd`를 적용한다. `항상`으로 바꾸면 모든 대화에 적용한다. 이 줄은 팀이 합의해서 바꾼다.

채팅 답변은 한국어 존댓말, 저장소 문서는 문어체(`~다`)로 쓴다.

## 협업 규칙

- 커밋 · push는 사용자가 요청했을 때만 한다.
- `main`에 직접 push하지 않는다. 브랜치를 만들어 push하고 PR을 연다. 병합은 저장소 주인이 확인한 뒤에 한다.
- PR 본문에 `Closes #번호`로 이슈를 잇는다.
- API 키 · 비밀번호 · 토큰은 어느 파일에도 적지 않는다. `.env`에만 두고 커밋하지 않는다.
- Skill 원본(`skills/`)을 고쳤으면 `python scripts/sync_skills.py`로 사본을 다시 만들고 `python scripts/check_skills.py`로 확인한 뒤 함께 커밋한다.
