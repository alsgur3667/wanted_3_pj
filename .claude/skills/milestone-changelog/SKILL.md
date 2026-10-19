---
name: milestone-changelog
description: Use when closing a GitHub milestone in this repository, or when asked to summarize what changed over a period. Writes a human-readable changelog entry into CHANGELOG.md from the commits and closed issues of that range.
---

# milestone-changelog — 마일스톤 변경 내역

마일스톤을 닫을 때, 그 기간의 커밋과 닫힌 이슈로 사람이 읽는 변경 내역을 `CHANGELOG.md`에 쓴다. 커밋을 갈래별로 묶고, 기술 메시지를 쓰는 사람 말로 바꾸고, 내부 작업은 거른다. ComposioHQ awesome-claude-skills의 changelog-generator 방식을 이 저장소에 맞게 새로 썼다.

## 언제

- [github-tracking](../github-tracking/SKILL.md)에서 마일스톤을 닫기 직전
- 사용자가 «변경 내역», «이번에 뭐 바뀌었나»를 물을 때

## 순서

1. 범위를 정한다. 마일스톤의 첫 커밋부터 마지막 커밋까지, 또는 날짜 범위로 정한다.
2. 자료를 모은다.
   - 커밋: `git log --format='%h %ad %s' --date=short <범위>`
   - 닫힌 이슈: `gh api "repos/{owner}/{repo}/issues?milestone={번호}&state=closed"`
3. 커밋 앞머리로 갈래를 나눈다.
   | 갈래 | 앞머리 |
   |---|---|
   | 새 기능 | `feat` |
   | 버그 수정 | `fix` |
   | 성능 · 구조 개선 | `perf` · `refactor` |
   | 테스트 | `test` |
   | 문서 · 설정 | `docs` · `chore` · `ci` — 읽는 사람에게 의미 있는 것만 |
4. 한 줄에 변화 하나를 쓴다. «무엇이 달라졌나»를 앱을 쓰는 사람이나 팀원의 말로 쓴다. 줄 끝 괄호에 커밋 해시 하나와 이슈 번호를 붙인다. 계획 문서 갱신 같은 내부 작업은 뺀다.
5. `CHANGELOG.md` 맨 위(최근이 위)에 `## M{번호} {이름} (기간)` 절로 넣는다. 예전 절은 지우지 않는다. 파일이 없으면 `# Changelog` 제목으로 새로 만든다.
6. 같은 요약 3~5줄을 마일스톤 설명이나 마지막 이슈 댓글에 남긴다(GitHub 변경은 승인받은 경우만).

## 지킬 것

- 숫자 · 모델 이름 · 기능 이름은 커밋 · 이슈에 있는 그대로 쓴다. 지어내지 않는다.
- 문어체(~다)로 쓴다.
- 비밀번호 · API 키 · 개인 경로는 옮기지 않는다.
