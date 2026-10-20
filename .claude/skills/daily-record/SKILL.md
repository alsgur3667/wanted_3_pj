---
name: daily-record
description: Use when a team member asks to write the day's work log or retrospective in this repository — «일일 작업 정리», «개발 기록 정리 · 작성», «회고 정리 · 작성», «오늘 마무리». Writes docs/devlog/ and docs/retro/ files from the shared templates, using git · PR · issue records and the member's own words.
---

# daily-record — 일일 작업 기록 · 회고

팀원 누구나 같은 형식으로 그날의 개발 기록과 회고를 남긴다. 형식은 이 폴더의 템플릿 두 개가 정한다.

| 요청 | 만드는 파일 | 템플릿 |
|---|---|---|
| «일일 작업 정리» · «개발 기록 정리» | `docs/devlog/YYYY-MM-DD-<GitHub 아이디>.md` | [devlog-template.md](devlog-template.md) |
| «회고 정리» | `docs/retro/YYYY-MM-DD-<GitHub 아이디>.md` | [retro-template.md](retro-template.md) |
| «오늘 마무리» | 위 두 파일 모두 | 두 템플릿 |

파일 이름에 GitHub 아이디를 붙인다. 같은 날 두 사람이 각자 기록해도 파일이 겹치지 않는다. 날짜는 따로 말하지 않으면 오늘이다.

## 진행 순서

1. 누구의 기록인지 정한다. `git config user.name` · `gh api user --jq .login`으로 아이디를 확인하고, 다르면 사용자에게 묻는다.
2. 그날의 근거를 모은다. 근거가 없는 활동은 만들지 않는다.
   - 커밋: `git log --all --author=<이름 또는 이메일> --since=<날짜> --until=<다음 날>`
   - PR · 이슈: `gh pr list --author <아이디> --state all` · `gh issue list --assignee <아이디> --state all`에서 그날 만들어지거나 바뀐 것
   - 일정 보드: 그날 상태가 바뀐 항목
   - 대화: 이 세션에서 사용자가 한 말과 결정
3. 같은 이름의 파일이 이미 있으면 덮어쓰지 않는다. 내용을 보여 주고 이어 쓸지 묻는다.
4. 템플릿의 절 순서와 제목을 그대로 쓰고, 해당 내용이 없는 절은 «없음»으로 남긴다. 템플릿의 안내 문장(`<!-- -->`)은 지운다.
5. 다 쓰면 파일 경로와 요약을 보여 준다. **커밋 · push는 사용자가 요청할 때만** 한다(AGENTS.md 협업 규칙).

## 개발 기록 작성 규칙

- 한 것은 작업 단위로 묶고, 항목마다 근거(PR · 이슈 번호 · 커밋 해시)를 붙인다.
- 계획한 것과 실제로 한 것을 나눈다. 병합되지 않은 PR은 «열림», 실행하지 않은 확인은 «확인 전»으로 적는다.
- 문제는 «무엇이 막혔나 → 원인 → 조치» 순서로 쓴다. 원인을 모르면 모른다고 쓴다.
- 테스트 수 · 시간 같은 숫자는 실제 실행 결과만 쓴다.

## 회고 작성 규칙

- 기준은 **사용자가 그날 한 말과 결정**이다. 에이전트가 한 일을 칭찬하는 글이 아니다.
- 이 세션에 그날의 대화가 없으면(새 세션 등) 추측하지 않는다. 사용자에게 세 가지를 묻고 답을 바탕으로 쓴다: 오늘 잘된 것, 막혔던 것, 내일 바꿀 것.
- Keep · Problem · Try는 각각 근거가 되는 장면(무슨 말 · 결정 · 결과)을 함께 적는다.
- Try는 다음에 실제로 할 수 있는 행동으로 쓴다(체크박스).

## 지킬 것

- 토큰 · 비밀번호 · 개인 PC 경로를 적지 않는다.
- 다른 팀원의 기록 파일을 고치지 않는다.
- 문장은 [plain-docs](../plain-docs/SKILL.md)를 따른다. 저장소 문서는 문어체(`~다`)로 쓴다.
