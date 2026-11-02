"""scripts/reset_demo.py — 목록을 보이고 확인을 받은 뒤에만 지운다."""

import reset_demo

PLAN = {"github": {"repo": "o/demo", "issues": [{"number": 44, "title": "쿠폰 적용 후 결제 금액 이상"}]},
        "notion": {"target": "40978aa9bb94", "pages": [{"id": "p1", "title": "진행 보고"}]}, "problems": []}


class FakeReset:
    DEMO_PROJECT = "쇼핑앱"

    def __init__(self, plan=PLAN):
        self.plan, self.ran = plan, []

    def find_demo_project(self, store):
        return {"name": "쇼핑앱", "members": []}

    def plan_reset(self, project, env):
        return self.plan

    def run_reset(self, project, env, numbers, page_ids):
        self.ran.append((numbers, page_ids))
        return {"deleted": numbers, "archived": page_ids, "failed": [], "problems": []}


def _patch(monkeypatch, fake):
    monkeypatch.setattr(reset_demo, "_load", lambda: (fake, None))


def test_describe_lists_everything():
    text = reset_demo.describe(PLAN)
    assert "이슈 1개를 지운다" in text and "#44 쿠폰 적용 후 결제 금액 이상" in text and "페이지 1개" in text


def test_dry_run_does_not_delete(monkeypatch, capsys):
    fake = FakeReset()
    _patch(monkeypatch, fake)
    assert reset_demo.main(["--dry-run"]) == 0 and fake.ran == []


def test_asks_and_stops_on_no(monkeypatch):
    fake = FakeReset()
    _patch(monkeypatch, fake)
    assert reset_demo.main([], ask=lambda _: "n") == 0 and fake.ran == []


def test_deletes_after_yes(monkeypatch, capsys):
    fake = FakeReset()
    _patch(monkeypatch, fake)
    assert reset_demo.main([], ask=lambda _: "y") == 0
    assert fake.ran == [([44], ["p1"])]
    assert "GitHub 이슈 1개 지움 · Notion 페이지 1개 휴지통" in capsys.readouterr().out


def test_nothing_to_delete(monkeypatch, capsys):
    fake = FakeReset({"github": {"repo": "o/demo", "issues": []}, "notion": None, "problems": []})
    _patch(monkeypatch, fake)
    assert reset_demo.main(["--yes"]) == 0 and fake.ran == []
    assert "지울 것이 없다" in capsys.readouterr().out
