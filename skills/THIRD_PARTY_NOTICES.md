# Skill 출처 · 이용 조건

## superpowers

| 항목 | 내용 |
|---|---|
| 원본 | [obra/superpowers](https://github.com/obra/superpowers) |
| 버전 | 7.0.0 (배포본의 package.json 기준) |
| 이용 조건 | MIT. 저작권 · 허가 문구를 [LICENSE](superpowers/LICENSE)에 그대로 둔다 |
| 범위 | 원본 `skills/` 아래 Skill 15개와 참고 · 보조 파일. 내용은 고치지 않았다 |
| 확인 | 파일별 SHA-256을 [SNAPSHOT.json](superpowers/SNAPSHOT.json)에 기록했고, `scripts/check_skills.py`가 검사한다 |

원본의 Git 커밋 ID는 확인하지 못해 버전과 내용 해시로 식별한다. 플러그인 등록 파일과 자동 실행 훅은 가져오지 않았다. `.gitattributes`가 이 폴더의 줄바꿈 변환을 꺼서, 운영체제가 달라도 해시가 유지된다.

## webapp-testing

| 항목 | 내용 |
|---|---|
| 원본 | [anthropics/skills](https://github.com/anthropics/skills) `skills/webapp-testing/`, 커밋 `dbd4588`(2026-10-09) |
| 이용 조건 | 폴더의 [LICENSE.txt](webapp-testing/LICENSE.txt) |
| 범위 | SKILL.md · scripts/with_server.py · examples 3개. 내용은 고치지 않았다 |

## 프로젝트판 Skill

`plain-docs` · `github-tracking` · `milestone-changelog` · `i-have-adhd`는 이 저장소에 맞게 쓴 것이다. 예시와 참조 문서를 이 프로젝트의 파일(AGENTS.md · README · `docs/`)로 바꿨다. `milestone-changelog`는 ComposioHQ awesome-claude-skills의 changelog-generator 방식을 참고해 새로 썼다.

이 Skill들의 외부 공개 라이선스는 정하지 않았다. superpowers의 MIT 라이선스를 저장소 전체에 적용한 것으로 해석하지 않는다.

## 변경 기록

2026-10-19: Skill 20개(superpowers 15 · webapp-testing · 프로젝트판 4개)를 넣고, 도구별 사본을 `scripts/sync_skills.py`로 만들었다.
