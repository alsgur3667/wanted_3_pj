"""작업 도구 토큰 보관: host/.env 값 위에, 앱 설정에서 넣은 값(윈도우 자격 증명 관리자)을 얹는다.

앱에서 넣은 값이 먼저다. 저장한 비밀값은 다시 꺼내 화면에 보여 주지 않는다(조회 API는 저장 여부만 돌려준다).
keyring 을 쓸 수 없는 곳(서버 리눅스 컨테이너 등)은 저장을 거절하고 .env 만 읽는다.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping

SERVICE = "ai-agency-host"


class CredentialError(Exception):
    """저장 · 지우기를 하지 못했다. 메시지는 사용자에게 그대로 보인다."""


def default_keyring():
    """윈도우 자격 증명 관리자 같은 진짜 저장소가 있을 때만 keyring 모듈을 돌려준다."""
    try:
        import keyring
        from keyring.backends import fail
    except ImportError:
        return None
    return None if isinstance(keyring.get_keyring(), fail.Keyring) else keyring


class Credentials(Mapping):
    """호스트가 env 자리에 그대로 쓰는 읽기용 Mapping. managed 키만 keyring 에서 찾는다."""

    def __init__(self, env: Mapping[str, str], ring=None, managed: Iterable[str] | None = None):
        self.env, self.ring = env, ring
        self.managed = set(managed) if managed is not None else None

    @property
    def writable(self) -> bool:
        return self.ring is not None

    def _is_managed(self, key: str) -> bool:
        return self.managed is None or key in self.managed

    def _saved(self, key: str) -> str | None:
        if self.ring is None or not self._is_managed(key):
            return None
        try:
            return self.ring.get_password(SERVICE, key) or None
        except Exception:   # 저장소가 잠겨 있거나 고장 나도 .env 로는 돈다
            return None

    def __getitem__(self, key: str) -> str:
        value = self._saved(key)
        if value is not None:
            return value
        return self.env[key]

    def __iter__(self) -> Iterator[str]:
        keys = dict.fromkeys(self.env)
        for key in self.managed or ():
            if self._saved(key) is not None:
                keys[key] = None
        return iter(keys)

    def __len__(self) -> int:
        return sum(1 for _ in self)

    def source(self, key: str) -> str:
        """app(앱에서 넣음) · env(host/.env) · none"""
        if self._saved(key) is not None:
            return "app"
        return "env" if self.env.get(key) else "none"

    def save(self, key: str, value: str) -> None:
        if self.ring is None:
            raise CredentialError("이 호스트에서는 앱으로 토큰을 저장할 수 없다(host/.env 를 쓴다)")
        if not value.strip():
            self.delete(key)
            return
        try:
            self.ring.set_password(SERVICE, key, value.strip())
        except Exception as e:
            raise CredentialError(f"토큰을 저장하지 못했다: {type(e).__name__}") from e

    def delete(self, key: str) -> None:
        if self.ring is None:
            raise CredentialError("이 호스트에서는 앱으로 토큰을 지울 수 없다(host/.env 를 쓴다)")
        try:
            if self.ring.get_password(SERVICE, key) is not None:
                self.ring.delete_password(SERVICE, key)
        except Exception as e:
            raise CredentialError(f"토큰을 지우지 못했다: {type(e).__name__}") from e
