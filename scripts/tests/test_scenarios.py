"""scripts/scenarios.py 시험 — 시나리오 파일 형식과 덮는 범위를 검사한다.

의도 · 노드 이름은 호스트의 핵심 흐름(host/agent_host/flow.py)과 같다. 10/26 팀원 시나리오 12개(S1-1 ~ E-2)와
박준호 시나리오를 YAML 하나로 합쳤다.
"""

from pathlib import Path

import pytest

import scenarios as sc

REPO = Path(__file__).resolve().parents[2]
GOOD = """
- id: S1-qa-bug-01
  title: QA가 버그를 말로 신고
  account: {id: qa1, name: 민지, role: non_dev, title: QA}
  situation: bug
  turns: ["결제 페이지에서 쿠폰을 쓰면 금액이 이상해요"]
  expect: {intent: request, node: request, approval: true}
  must: [재현]
  forbid: ["PR #"]
  human_check: 재현 단계가 말한 내용만으로 채워졌나
"""


def _write(tmp_path, text, name="a.yaml"):
    (tmp_path / name).write_text(text, encoding="utf-8")
    return tmp_path


def test_good_file_loads_without_problems(tmp_path):
    items, problems = sc.load(_write(tmp_path, GOOD))
    assert problems == [] and items[0]["id"] == "S1-qa-bug-01"


def test_intent_and_node_names_follow_the_host_flow():
    import sys

    sys.path.insert(0, str(REPO / "host"))
    from agent_host.flow import INTENTS, NODES

    assert set(sc.INTENT_NODE) == set(INTENTS) and set(sc.INTENT_NODE.values()) == set(NODES)


@pytest.mark.parametrize("broken, word", [
    (GOOD.replace("  situation: bug\n", ""), "situation"),
    (GOOD.replace("intent: request, node: request", "intent: request, node: status"), "request"),
    (GOOD.replace("intent: request, node: request", "intent: dance, node: dance"), "dance"),
    (GOOD.replace("role: non_dev", "role: boss"), "boss"),
    (GOOD.replace('turns: ["결제 페이지에서 쿠폰을 쓰면 금액이 이상해요"]', "turns: []"), "turns"),
    (GOOD + "  tracker: {issues: [{number: 3}]}\n", "tracker"),
    (GOOD + "  tracker: [1, 2]\n", "tracker"),
    (GOOD + "  channel: 잡담\n", "channel"),
    (GOOD + "  images: [{file: docs/demo/captures/없음.png, text: x}]\n", "images"),
    (GOOD.replace("approval: true}", "approval: true, result: maybe}"), "result"),
    (GOOD.replace("intent: request, node: request, approval: true", "intent: null, node: null, approval: false"),
     "result"),
])
def test_broken_scenarios_are_reported_with_id(tmp_path, broken, word):
    _, problems = sc.load(_write(tmp_path, broken))
    assert any(word in p for p in problems), problems
    assert all(p.startswith("S1-qa-bug-01") or "a.yaml" in p for p in problems)


def test_optional_fields(tmp_path):
    """tracker(demo 또는 이슈 목록) · images(캡처 + 이미지 속 글자) · channel · model off · 기대 결과(result)."""
    extra = ('  tracker: demo\n  channel: 팀 채팅\n  model: off\n'
             '  images: [{file: docs/demo/captures/01-checkout-coupon.png, text: "쿠폰 할인 -10,000원"}]\n')
    items, problems = sc.load(_write(tmp_path, GOOD.replace("approval: true}", "approval: true, result: asked}") + extra))
    assert problems == [] and items[0]["tracker"] == "demo"
    silent = GOOD.replace("intent: request, node: request, approval: true",
                          "intent: null, node: null, approval: false, result: silent")
    other = tmp_path / "silent"
    other.mkdir()
    assert sc.load(_write(other, silent))[1] == []


def test_duplicate_ids_across_files_are_reported(tmp_path):
    _write(tmp_path, GOOD, "a.yaml")
    _write(tmp_path, GOOD, "b.yaml")
    _, problems = sc.load(tmp_path)
    assert any("중복" in p for p in problems)


def test_coverage_lists_nodes_and_situations_not_yet_covered(tmp_path):
    items, _ = sc.load(_write(tmp_path, GOOD))
    missing = sc.coverage(items)
    assert "request" not in missing["nodes"] and "meeting" in missing["nodes"]
    assert "bug" not in missing["situations"] and "team_chat" in missing["situations"]


def test_repo_scenarios_are_valid_and_cover_every_node_and_situation():
    """저장소의 시나리오 세트(docs/tests/scenarios)는 형식이 맞고, 모든 노드 · 상황을 한 번 이상 덮는다."""
    items, problems = sc.load(REPO / "docs" / "tests" / "scenarios")
    assert problems == []
    assert 20 <= len(items) <= 40   # 10/27 녹음 회의 3개를 더해 32개
    assert sc.coverage(items) == {"nodes": [], "situations": []}


def test_repo_scenarios_keep_the_teammate_scenarios_with_the_same_ids():
    """docs/testing/scenarios.md 의 12개(10/26, 민혁)는 ID 를 그대로 둔다. 시험 기록 표가 이 ID 로 쓰여 있다."""
    ids = {it["id"] for it in sc.load(REPO / "docs" / "tests" / "scenarios")[0]}
    assert {"S1-1", "S1-2", "S1-3", "S1-4", "S3-1", "S3-2", "S4-1", "D-1", "F-1", "U-1", "E-1", "E-2"} <= ids


def test_repo_scenarios_reproduce_the_problems_seen_on_10_23_and_10_26():
    items, _ = sc.load(REPO / "docs" / "tests" / "scenarios")
    tags = {t for it in items for t in it.get("tags", [])}
    assert {"10-23-조언에-이슈", "10-23-지어내기", "10-23-완료-보고", "10-26-목록-누락", "10-26-근거없는-다음단계"} <= tags


def test_markdown_table_has_one_row_per_scenario_with_route_and_check(tmp_path):
    items, _ = sc.load(_write(tmp_path, GOOD))
    table = sc.markdown_table(items)
    lines = table.strip().splitlines()
    assert lines[0].startswith("| ID |") and len(lines) == 3
    assert "S1-qa-bug-01" in lines[2] and "request → request" in lines[2] and "재현 단계" in lines[2]


def test_scenarios_doc_table_is_generated_from_the_yaml():
    """docs/testing/scenarios.md 의 시나리오 표는 YAML 에서 만든다(손으로 고치면 어긋남). 다시 만들기: scenarios.py --write-doc"""
    doc = (REPO / "docs" / "testing" / "scenarios.md").read_text(encoding="utf-8")
    items, _ = sc.load(REPO / "docs" / "tests" / "scenarios")
    start, end = doc.index(sc.TABLE_START) + len(sc.TABLE_START), doc.index(sc.TABLE_END)
    assert doc[start:end].strip() == sc.markdown_table(items).strip()


def test_repo_yaml_has_no_unquoted_hash_that_would_cut_text():
    """YAML 은 따옴표 없는 « #» 뒤를 주석으로 버린다(10/26: «비슷한 #2(닫힘)…»이 «비슷한»으로 잘림). 이런 값은 따옴표로 감싼다."""
    cut = []
    for f in sorted((REPO / "docs" / "tests" / "scenarios").glob("*.yaml")):
        for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            key, sep, value = line.strip().partition(": ")
            if sep and not line.lstrip().startswith("#") and value[:1] not in "\"'[{" and " #" in value:
                cut.append(f"{f.name}:{n}")
    assert cut == []


def test_audio_field_is_checked_and_shown(tmp_path):
    ok = GOOD + '  audio: {name: 회의.m4a, transcript: ["쿠폰은 한 장만", "(확인 필요)"]}\n'
    items, problems = sc.load(_write(tmp_path, ok))
    assert problems == [] and "녹음 회의.m4a" in sc.markdown_table(items)
    bad = tmp_path / "bad"
    bad.mkdir()
    _, problems = sc.load(_write(bad, GOOD + "  audio: {name: 회의.m4a, transcript: 쿠폰}\n"))
    assert any("audio" in p for p in problems)
