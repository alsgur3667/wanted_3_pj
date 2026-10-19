---
name: github-tracking
description: Use when recording or managing this repository's progress through GitHub Issues, Milestones and Projects — opening or closing work items, linking PRs to issues, or reconciling issue state with the devlog.
---

# github-tracking — 작업과 GitHub 진행 기록 연결

작업 계획 · 검증 근거와 GitHub의 이슈 · 마일스톤 · 프로젝트 보드를 연결한다. 로컬 문서 작성, GitHub 조회, GitHub 변경, 커밋 · push는 서로 다른 작업 범위다. 각각 따로 승인받는다.

## 먼저 읽을 것

1. [AGENTS.md](../../../AGENTS.md) — 협업 규칙과 승인 범위
2. [README.md](../../../README.md) · [docs/](../../../docs) — 아키텍처와 개발 기록(`docs/devlog/`) · 회고(`docs/retro/`)
3. 지금 사용자 요청 — 무엇을 어디까지 해도 되는지

## 진행 순서

1. 대상을 확인한다. 저장소, 마일스톤, 프로젝트 보드의 소유자 · 번호 · 접근 권한을 따로 확인한다(`gh repo view` · `gh api`).
2. 중복을 찾는다. 같은 제목이나 식별자의 열린 · 닫힌 이슈, 마일스톤, 보드 항목을 먼저 검색한다.
3. 만들거나 고칠 항목과 완료 근거를 정한다. 팀원이 정한 담당자 · 기한 · 우선순위는 덮어쓰지 않는다.
4. 승인받은 변경만 하고, 결과를 다시 조회해 반영됐는지 확인한다. 생성 응답이 불분명하면 다시 만들지 말고 기존 항목부터 찾는다.
5. 성공 · 미반영 · 충돌을 나눠 보고한다. 하지 않은 원격 작업을 완료로 적지 않는다.

## 기록의 역할

| 기록 | 담는 내용 |
|---|---|
| Issue | 구체적인 작업, 담당, 논의, 완료 근거 |
| Milestone | 단계 목표와 거기에 묶인 이슈 |
| Project 보드 | 상태 · 우선순위 · 담당 · 일정 보기. 이슈의 실제 상태와 어긋나면 다시 확인한다 |
| PR | 코드 변경. 본문에 `Closes #번호`로 이슈를 잇는다 |
| `docs/devlog/` | 날짜별 개발 기록. 이슈 번호를 함께 적는다 |
| `CHANGELOG.md` | 마일스톤을 닫을 때 쓰는 변경 내역([milestone-changelog](../milestone-changelog/SKILL.md)) |

## 지킬 것

- PR이 병합되지 않았거나 push되지 않은 작업은 Done으로 옮기지 않는다. `Closes #번호`가 적혀 있다고 이슈가 닫혔다고 가정하지 않는다.
- 취소 · 중복으로 닫은 이슈를 완료로 세지 않는다. 닫을 때 `state_reason`(completed · not_planned)을 맞게 고른다.
- 마일스톤을 닫기 전에 열린 이슈와 완료 근거를 확인한다. 남은 일을 다른 마일스톤으로 옮겨 완료처럼 보이게 하지 않는다.
- 마일스톤을 닫을 때 일정 보드를 파일로 내보낸다: `python scripts/project_board.py export --owner <보드 주인> --number <번호>` → `docs/tracking/project-export.json`을 함께 커밋한다. 보드는 git 밖에 있어 clone 해도 따라오지 않기 때문이다.
- 삭제 · 재개 · 기한 변경 · 권한 변경 · 릴리스 · 태그 · 병합은 그 행동을 따로 요청받았을 때만 한다.
- 토큰 · 비밀번호 · 개인 PC 경로를 이슈나 문서에 적지 않는다.

## 예

이슈 생성 응답이 시간 초과로 끝났고, 보드 검색 결과는 비어 있다. 먼저 저장소의 열린 · 닫힌 이슈에서 같은 제목을 찾는다. 찾으면 그 이슈를 다시 쓴다. 이슈는 있고 보드 연결만 실패했다면, 연결만 «반영 대기»로 보고한다. 없다는 확인이 불완전하면 새로 만들지 않는다.

## 보고

확인 · 변경한 대상, 검증 근거, 남은 충돌 · 미반영을 짧게 적는다. 문서만 고쳤다면 «GitHub 변경 없음»을 밝힌다.
