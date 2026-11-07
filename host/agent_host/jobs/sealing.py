"""열쇠와 봉인: 체크포인트와 비공개 기록에는 인수 시험이 평문으로 들어간다. 디스크에 평문으로 두지 않는다.

한계: 같은 Windows 계정의 프로세스는 DPAPI 열쇠도 풀 수 있다. 열쇠 파일은 금지 규칙 안에 두고 자식 환경에 넘기지 않으며,
건드린 흔적이 있으면 제출 때 막는다. 본인 PC · 본인 작업 전제이고, 공용으로 넓힐 때는 별도 계정이나 샌드박스를 쓴다.
"""

from __future__ import annotations

import base64
import os
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from langgraph.checkpoint.serde.encrypted import EncryptedSerializer
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer

KEY_FILE = ".job-key"
CIPHER_NAME = "aesgcm"
SEALED = "sealed1:"
KEY_BYTES = 32
NONCE_BYTES = 12


def _dpapi(data: bytes, protect: bool) -> bytes:
    """이 Windows 계정만 풀 수 있게 싼다. Windows 밖에서는 파일 권한에 맡긴다."""
    if os.name != "nt":
        return data
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_char))]

    crypt = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    buffer = ctypes.create_string_buffer(data, len(data))
    source, target = Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char))), Blob()
    call = crypt.CryptProtectData if protect else crypt.CryptUnprotectData
    # 끝에서 둘째 값 1: 화면에 묻지 않는다(CRYPTPROTECT_UI_FORBIDDEN)
    if not call(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(target)):
        raise OSError(ctypes.get_last_error(), "DPAPI 실패")
    try:
        return ctypes.string_at(target.data, target.size)
    finally:
        kernel.LocalFree(target.data)


class Sealer:
    """langgraph 의 CipherProtocol(encrypt · decrypt)을 겸한다."""

    def __init__(self, key: bytes):
        self.key = key
        self._aes = AESGCM(key)

    def encrypt(self, plaintext: bytes) -> tuple[str, bytes]:
        nonce = os.urandom(NONCE_BYTES)
        return CIPHER_NAME, nonce + self._aes.encrypt(nonce, plaintext, None)

    def decrypt(self, ciphername: str, ciphertext: bytes) -> bytes:
        if ciphername != CIPHER_NAME:
            raise ValueError(f"모르는 암호: {ciphername}")
        return self._aes.decrypt(ciphertext[:NONCE_BYTES], ciphertext[NONCE_BYTES:], None)

    def seal(self, text: str) -> str:
        """한 줄로 봉인한다. 파일 끝에 덧붙여 쓸 수 있다."""
        _, data = self.encrypt(text.encode("utf-8", "backslashreplace"))
        return SEALED + base64.b64encode(data).decode("ascii") + "\n"

    def open_lines(self, text: str) -> str:
        """봉인한 줄을 푼다. 봉인하지 않은 줄은 그대로 둔다. 풀지 못하면 ValueError."""
        out = []
        for line in text.splitlines(keepends=True):
            if not line.startswith(SEALED):
                out.append(line)
                continue
            try:
                data = base64.b64decode(line[len(SEALED):].strip(), validate=True)
                out.append(self.decrypt(CIPHER_NAME, data).decode("utf-8"))
            except (InvalidTag, ValueError) as e:
                raise ValueError("봉인을 풀지 못했다") from e
        return "".join(out)


def load_sealer(home: Path) -> Sealer:
    """기록 폴더의 열쇠를 읽거나 처음이면 만든다. 깨진 열쇠를 새로 덮으면 이어 갈 작업을 잃으므로 알리고 멈춘다."""
    home = Path(home)
    home.mkdir(parents=True, exist_ok=True)
    path = home / KEY_FILE
    if not path.exists():
        # 다 쓴 파일만 제자리에 놓는다. 곧바로 열어 쓰면 동시에 읽는 쪽이 빈 열쇠를 읽는다(11/07 측정: 스레드 6개 15회에 35건)
        key = os.urandom(KEY_BYTES)
        temp = home / f"{KEY_FILE}.{os.urandom(4).hex()}.tmp"
        try:
            temp.write_bytes(_dpapi(key, protect=True))
            if os.name != "nt":
                os.chmod(temp, 0o600)
            os.link(temp, path)     # 이미 있으면 실패하므로 먼저 만든 열쇠를 덮지 않는다
            return Sealer(key)
        except FileExistsError:
            pass
        finally:
            temp.unlink(missing_ok=True)
    try:
        key = _dpapi(path.read_bytes(), protect=False)
    except OSError as e:
        raise RuntimeError(f"열쇠 파일을 읽지 못했다: {path}") from e
    if len(key) != KEY_BYTES:
        raise RuntimeError(f"열쇠 파일이 깨졌다: {path}")
    return Sealer(key)


def checkpoint_serde(sealer: Sealer) -> EncryptedSerializer:
    """옛 평문 체크포인트는 그대로 읽는다(타입에 + 가 없으면 평문으로 본다)."""
    return EncryptedSerializer(sealer, JsonPlusSerializer())
