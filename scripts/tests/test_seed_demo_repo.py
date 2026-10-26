"""scripts/seed_demo_repo.py 시험 — 네트워크 없이 «무엇을 만들지» 계획과 이슈 번호 채우기만 검사한다."""

import pytest

import seed_demo_repo as sd


SPEC = {
    "files": {"README.md": "# 데모"},
    "labels": [{"name": "버그", "color": "d73a4a", "description": "고장"}],
    "milestone": {"title": "금요일 배포", "due_on": "2026-10-30T09:00:00Z"},
    "issues": [
        {"title": "쿠폰 버그", "body": "본문", "labels": ["버그"], "state": "closed"},
        {"title": "정렬 옵션", "body": "본문", "labels": [], "milestone": True},
    ],
    "pulls": [
        {"title": "정렬 추가", "branch": "feat/sort", "files": {"a.js": "x"}, "body": "{이슈:정렬 옵션} 해결"},
    ],
}


def kinds(steps):
    return [s[0] for s in steps]


def test_빈_저장소면_파일_라벨_마일스톤_이슈_PR_순서로():
    steps = sd.plan(SPEC, sd.State())
    assert kinds(steps) == ["file", "label", "milestone", "issue", "issue", "pull"]


def test_이미_있는_것은_건너뛴다():
    state = sd.State(files={"README.md"}, milestone=True,
                     issues={"쿠폰 버그": 1, "정렬 옵션": 2}, pulls={"정렬 추가"})
    # 라벨은 --force로 덮어써도 안전해 늘 맞춘다
    assert kinds(sd.plan(SPEC, state)) == ["label"]


def test_닫힌_이슈는_만든_뒤_닫기까지_한_단계():
    issue = [s for s in sd.plan(SPEC, sd.State()) if s[0] == "issue"][0][1]
    assert issue["title"] == "쿠폰 버그" and issue["state"] == "closed"


def test_PR_본문의_이슈_자리를_번호로_채운다():
    assert sd.fill_refs("{이슈:정렬 옵션} 해결", {"정렬 옵션": 7}) == "#7 해결"


def test_없는_이슈를_가리키면_멈춘다():
    with pytest.raises(sd.SeedError):
        sd.fill_refs("{이슈:없는 제목}", {})


def test_내장_시연_데이터가_스스로_맞는다():
    # PR 본문이 가리키는 이슈는 모두 시연 데이터 안에 있어야 한다
    titles = {i["title"]: n for n, i in enumerate(sd.DEMO["issues"], 1)}
    for pr in sd.DEMO["pulls"]:
        sd.fill_refs(pr["body"], titles)
    labels = {lb["name"] for lb in sd.DEMO["labels"]}
    assert all(set(i["labels"]) <= labels for i in sd.DEMO["issues"])
