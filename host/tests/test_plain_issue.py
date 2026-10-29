"""비개발자에게 가는 글의 «이슈»를 코드가 «등록한 문제»로 바꾼다(10/29: 지시문만으로는 42개 중 30개에 남았다)."""

from agent_host.plainwords import PlainIssueStream, plain_issue


def test_이슈를_등록한_문제로_바꾸고_조사는_그대로_맞는다():
    assert plain_issue("이슈 #126을 만들었어요. 이슈는 열림, 이슈가 3개") == \
        "등록한 문제 #126을 만들었어요. 등록한 문제는 열림, 등록한 문제가 3개"


def test_주소의_issues_는_건드리지_않는다():
    url = "https://github.com/o/r/issues/126"
    assert plain_issue(f"이슈 {url}") == f"등록한 문제 {url}"


def test_흘려_보내는_글에서_낱말이_둘로_잘려도_바꾼다():
    s = PlainIssueStream()
    out = "".join(s.feed(part) for part in ["관련 이", "슈 #8", "이 있어요. 끝이"]) + s.flush()
    assert out == "관련 등록한 문제 #8이 있어요. 끝이"
