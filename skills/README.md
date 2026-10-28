# Skill 사용 안내

Skill은 AI 코딩 도구가 특정 작업을 할 때 따라 하는 절차서다. 이 저장소는 Skill을 함께 커밋해서, clone하면 팀원 모두 같은 Skill을 쓴다.

## 들어 있는 Skill

| 묶음 | Skill | 하는 일 |
|---|---|---|
| 작업 흐름 | `using-superpowers` | 작업 전에 맞는 Skill을 먼저 열게 하는 입구 |
| | `brainstorming` · `writing-plans` | 무엇을 만들지 합의하고, 작업을 나눠 계획을 쓴다 |
| | `executing-plans` · `subagent-driven-development` · `dispatching-parallel-agents` | 계획을 직접 실행하거나 하위 에이전트에게 나눠 맡긴다 |
| | `test-driven-development` · `systematic-debugging` · `verification-before-completion` | 테스트를 먼저 쓰고, 원인을 찾은 뒤 고치고, 확인한 뒤에만 «됐다»고 한다 |
| | `requesting-code-review` · `receiving-code-review` | 리뷰를 요청하고, 받은 리뷰를 따져 본 뒤 반영한다 |
| | `using-git-worktrees` · `finishing-a-development-branch` | 작업 폴더를 분리하고, 브랜치를 PR로 마무리한다 |
| | `writing-skills` · `diagnosing-superpowers` | Skill을 새로 만들고, Skill이 엇나간 원인을 찾는다 |
| 문서 | `plain-docs` | 처음 읽는 팀원이 한 번에 이해하는 문장으로 문서를 쓴다 |
| 화면 확인 | `webapp-testing` | Playwright로 로컬 웹 화면을 열어 누르고 캡처하고 콘솔 오류를 본다 |
| 진행 기록 | `github-tracking` | 이슈 · 마일스톤 · 프로젝트 보드로 진행을 기록한다 |
| | `milestone-changelog` | 마일스톤을 닫을 때 `CHANGELOG.md`에 변경 내역을 쓴다 |
| 일일 기록 | `daily-record` | «일일 작업 정리» · «회고 정리»라고 하면 공용 템플릿대로 `docs/devlog/YYYY-MM-DD-아이디.md` · `docs/retro/YYYY-MM-DD-아이디.md`를 쓴다 |
| 회의록 | `meeting-notes` | Alt 노트 공유 링크를 주면 `scripts/alt_minutes.py`로 `docs/meetings/<날짜>/<시각>-<종류>.md`를 만들고 목록을 갱신한다. 본문은 Alt AI 요약 그대로 |
| 발표 자료 | `prompt-viewer` | «지시문 페이지 갱신»이라고 하면 `docs/flow/prompts/build/build_prompt_viewer.py`로 실제 동작을 녹화해 `docs/flow/prompts/manager-prompts.html`(어떤 역할의 모델이 무엇을 받고 돌려주는지)을 다시 만든다 |
| 답변 형식 | `i-have-adhd` | 결론을 먼저 말하고 단계를 짧은 번호 목록으로 쓴다. 스위치로 켠다(아래) |

## 도구별 사용

| 도구 | 규칙 파일 | Skill을 찾는 위치 |
|---|---|---|
| Claude Code | `CLAUDE.md` → `@AGENTS.md`로 규칙을 불러온다 | `.claude/skills/` |
| Codex | `AGENTS.md`를 직접 읽는다 | `.agents/skills/` |

대부분은 도구가 작업에 맞는 Skill을 스스로 연다. 직접 부를 때는 Claude Code에서 `/brainstorming`처럼 이름을 입력하고, Codex에서는 «brainstorming Skill을 써서 …»처럼 요청한다.

## i-have-adhd 스위치

[AGENTS.md](../AGENTS.md)의 «답변 형식» 절에 스위치 줄이 하나 있다.

```
- i-have-adhd: 요청 시
```

| 값 | 결과 |
|---|---|
| `요청 시` (지금) | 「adhd 모드」라고 말한 사람의 대화에만 적용한다. 다른 팀원의 답변 형식은 바뀌지 않는다 |
| `항상` | 이 저장소의 모든 대화에 적용한다 |

팀 전체로 켜려면 이 줄만 `항상`으로 바꿔 PR로 올린다. Skill 파일은 고치지 않는다. 혼자만 항상 쓰고 싶으면 저장소를 고치지 말고 개인 설정 파일(Claude Code `~/.claude/CLAUDE.md`, Codex `~/.codex/AGENTS.md`)에 적는다.

## webapp-testing의 범위

Playwright는 브라우저 화면만 다룬다. 이 프로젝트에서는 다음에 쓴다.

- Flutter 앱의 웹 빌드(`flutter run -d chrome` 또는 `flutter build web` 결과)
- FastAPI의 `/docs` 화면과 API 응답 확인

Android · iOS 앱 화면과 데스크톱 앱 창은 다루지 못한다. 그쪽은 Flutter의 `integration_test`로 확인한다. Playwright 설치(`pip install playwright` → `playwright install chromium`)는 처음 쓸 때 한 번 한다.

## Skill을 고칠 때

1. 원본은 `skills/`에만 있다. 사본(`.claude/skills/` · `.agents/skills/`)은 손으로 고치지 않는다.
2. 원본을 고친 뒤 `python scripts/sync_skills.py`로 사본을 다시 만든다.
3. `python scripts/check_skills.py`로 확인한다. 이 스크립트는 superpowers 원문 해시, 사본 두 벌, 규칙 파일(CLAUDE.md 한 줄 불러오기 · 스위치 줄)을 검사한다.
4. 원본 · 사본을 함께 커밋한다.

`skills/superpowers/`와 `skills/webapp-testing/`은 외부 원문이라 고치지 않는다. 바꾸고 싶으면 프로젝트판 Skill을 따로 만든다. 출처와 이용 조건은 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)에 있다.
