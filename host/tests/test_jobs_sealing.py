"""열쇠와 봉인: 인수 시험이 든 기록을 디스크에 평문으로 두지 않는다."""

from __future__ import annotations

import pytest
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer

from agent_host.jobs.records import JobRecords, Masker
from agent_host.jobs.sealing import KEY_FILE, SEALED, checkpoint_serde, load_sealer


def test_같은_폴더의_열쇠는_같고_글을_되돌린다(tmp_path):
    a, b = load_sealer(tmp_path), load_sealer(tmp_path)
    sealed = a.seal("비밀 글\n둘째 줄\n")
    assert "비밀".encode() not in sealed.encode() and sealed.count("\n") == 1
    assert b.open_lines(sealed) == "비밀 글\n둘째 줄\n"


def test_같은_글도_봉인할_때마다_다르다(tmp_path):
    s = load_sealer(tmp_path)
    assert s.seal("x") != s.seal("x")


def test_고친_글은_열지_못한다(tmp_path):
    s = load_sealer(tmp_path)
    sealed = s.seal("x")
    with pytest.raises(ValueError):
        # 끝 글자는 base64 의 남는 비트만 바꿀 수 있어 가운데를 고친다
        at = len(SEALED) + 12
        s.open_lines(sealed[:at] + ("A" if sealed[at] != "A" else "B") + sealed[at + 1:])


def test_다른_열쇠로는_열지_못한다(tmp_path):
    sealed = load_sealer(tmp_path / "a").seal("x")
    with pytest.raises(ValueError):
        load_sealer(tmp_path / "b").open_lines(sealed)


def test_봉인하지_않은_줄은_그대로_돌려준다(tmp_path):
    assert load_sealer(tmp_path).open_lines("평문\n") == "평문\n"


def test_짝_없는_글자도_봉인한다(tmp_path):
    s = load_sealer(tmp_path)
    assert "앞" in s.open_lines(s.seal("앞\ud83d뒤"))


def test_열쇠_파일에_열쇠가_그대로_있지_않다(tmp_path):
    s = load_sealer(tmp_path)
    assert s.key not in (tmp_path / KEY_FILE).read_bytes()


def test_깨진_열쇠_파일은_새로_만들지_않고_알린다(tmp_path):
    (tmp_path / KEY_FILE).write_bytes(b"broken")
    with pytest.raises(RuntimeError):
        load_sealer(tmp_path)
    assert (tmp_path / KEY_FILE).read_bytes() == b"broken"


def test_체크포인트_직렬화는_암호화하고_옛_평문도_읽는다(tmp_path):
    serde, plain = checkpoint_serde(load_sealer(tmp_path)), JsonPlusSerializer()
    typ, data = serde.dumps_typed({"x": "비밀"})
    assert "+" in typ and "비밀".encode() not in data
    assert serde.loads_typed((typ, data)) == {"x": "비밀"}
    assert serde.loads_typed(plain.dumps_typed({"x": "옛값"})) == {"x": "옛값"}


def _sealed_records(tmp_path, sealer):
    return JobRecords(tmp_path / "job", tmp_path / "private", Masker([]), sealer=sealer)


def test_비공개_기록은_봉인되고_끝나면_평문으로_옮겨진다(tmp_path):
    rec = _sealed_records(tmp_path, load_sealer(tmp_path))
    rec.transcript_writer(1, private=True)("비밀 시험\n")
    rec.denied("차단 글", private=True)
    raw = b"".join(p.read_bytes() for p in (tmp_path / "private").rglob("*") if p.is_file())
    assert "비밀".encode() not in raw and "차단".encode() not in raw
    rec.publish_private()
    assert (tmp_path / "job" / "transcript" / "1.jsonl").read_text(encoding="utf-8") == "비밀 시험\n"
    assert (tmp_path / "job" / "denied.jsonl").read_text(encoding="utf-8") == "차단 글\n"
    assert not (tmp_path / "private").exists()


def test_공개_기록은_봉인하지_않는다(tmp_path):
    rec = _sealed_records(tmp_path, load_sealer(tmp_path))
    rec.call({"call": 1, "step": "설계"})
    assert "설계" in (tmp_path / "job" / "calls.jsonl").read_text(encoding="utf-8")


def test_열지_못한_기록은_지우지_않고_센다(tmp_path):
    rec = _sealed_records(tmp_path, load_sealer(tmp_path / "a"))
    rec.transcript_writer(1, private=True)("비밀\n")
    rec.sealer = load_sealer(tmp_path / "b")
    rec.publish_private()
    assert rec.failures == 1 and (tmp_path / "private" / "transcript" / "1.jsonl").exists()
    assert not (tmp_path / "job" / "transcript" / "1.jsonl").exists()
