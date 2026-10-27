"""앱에서 넣은 토큰: .env 위에 윈도우 자격 증명 관리자(keyring) 값을 얹는다."""

import pytest

from agent_host.credentials import Credentials, CredentialError


class FakeKeyring:
    def __init__(self):
        self.saved = {}

    def get_password(self, service, key):
        return self.saved.get((service, key))

    def set_password(self, service, key, value):
        self.saved[(service, key)] = value

    def delete_password(self, service, key):
        self.saved.pop((service, key), None)


def test_저장한_값이_env보다_먼저다():
    creds = Credentials({"GITHUB_TOKEN": "from-env"}, FakeKeyring())
    assert creds["GITHUB_TOKEN"] == "from-env"
    creds.save("GITHUB_TOKEN", "from-app")
    assert creds["GITHUB_TOKEN"] == "from-app"
    assert creds.source("GITHUB_TOKEN") == "app"


def test_지우면_env_값으로_돌아간다():
    creds = Credentials({"GITHUB_TOKEN": "from-env"}, FakeKeyring())
    creds.save("GITHUB_TOKEN", "from-app")
    creds.delete("GITHUB_TOKEN")
    assert creds["GITHUB_TOKEN"] == "from-env"
    assert creds.source("GITHUB_TOKEN") == "env"


def test_아무데도_없으면_없다():
    creds = Credentials({}, FakeKeyring())
    assert creds.get("NOTION_TOKEN") is None
    assert "NOTION_TOKEN" not in creds
    assert creds.source("NOTION_TOKEN") == "none"


def test_keyring이_없으면_저장을_거절하고_env만_읽는다():
    creds = Credentials({"JIRA_EMAIL": "a@b.c"}, None)
    assert creds.writable is False
    assert creds["JIRA_EMAIL"] == "a@b.c"
    with pytest.raises(CredentialError):
        creds.save("JIRA_API_TOKEN", "x")


def test_빈_값_저장은_지우기다():
    ring = FakeKeyring()
    creds = Credentials({}, ring)
    creds.save("SLACK_BOT_TOKEN", "x")
    creds.save("SLACK_BOT_TOKEN", "  ")
    assert creds.get("SLACK_BOT_TOKEN") is None


def test_env_외의_키도_꺼내_볼_수_있다():
    creds = Credentials({"OPENAI_MODEL": "m"}, FakeKeyring())
    assert creds["OPENAI_MODEL"] == "m"   # 호스트 env 자리를 그대로 대신한다
