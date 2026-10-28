"""scripts/score_ocr.py 시험 — 모델 없이, 저장된 출력과 정답 글로 정확도만 센다."""

import json

import score_ocr as so

TRUTH = {"a.png": "로그인 버튼이 눌리지 않아요", "b.png": "합계 2,350,000원"}


def _data(outputs):
    return {"truth": "truth.json", "models": [{"name": "M", "gpu_mib": 100, "outputs": outputs}]}


def test_same_text_is_100_and_spaces_are_ignored():
    rows = so.score(_data({"a.png": {"text": "로그인 버튼이눌리지 않아요", "sec": 1.0},
                           "b.png": {"text": "합계 2,350,000원", "sec": 3.0}}), TRUTH)
    assert rows[0]["per_image"] == [100.0, 100.0]
    assert rows[0]["mean"] == 100.0
    assert rows[0]["sec"] == 2.0


def test_one_wrong_letter_lowers_that_image_only():
    rows = so.score(_data({"a.png": {"text": "로그인 버튼이 놀리지 않아요", "sec": 1.0},
                           "b.png": {"text": "합계 2,350,000원", "sec": 1.0}}), TRUTH)
    assert rows[0]["per_image"][0] == round((1 - 1 / 12) * 100, 1)   # 공백을 빼면 12자 중 1자
    assert rows[0]["per_image"][1] == 100.0


def test_missing_output_counts_as_all_wrong():
    rows = so.score(_data({"a.png": {"text": "로그인 버튼이 눌리지 않아요", "sec": 1.0}}), TRUTH)
    assert rows[0]["per_image"] == [100.0, 0.0]


def test_table_lists_models_in_given_order(tmp_path):
    (tmp_path / "truth.json").write_text(json.dumps(TRUTH, ensure_ascii=False), encoding="utf-8")
    data = {"truth": "truth.json", "models": [
        {"name": "첫째", "gpu_mib": 9319, "outputs": {k: {"text": v, "sec": 1} for k, v in TRUTH.items()}},
        {"name": "둘째", "gpu_mib": None, "outputs": {}}]}
    path = tmp_path / "run.json"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    md = so.main([str(path)])
    assert md.index("첫째") < md.index("둘째")
    assert "9.1GB" in md and "| 100.0 |" in md
