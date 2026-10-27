"""채팅 첨부: 이미지는 복사해 두고 글자를 OCR로 읽어 매니저가 근거로 쓰게 한다. 녹음은 받아쓰기 전까지 잠깐 둔다.

비개발자는 오류 화면을 캡처해서 올린다. 매니저(LLM)는 그림을 직접 보지 않고 OCR로 읽은 글자를 받는다.
원본은 내 PC의 호스트 데이터 폴더에만 복사해 둔다(`uploads/`). 앱은 `/uploads/<id>`로 미리보기를 그린다.
"""

from __future__ import annotations

import json
import re
import shutil
import uuid
from collections.abc import Callable
from pathlib import Path

from agent_host.transcribe import AUDIO_EXT

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".bmp", ".webp", ".gif"}
MAX_BYTES = 15 * 1024 * 1024
AUDIO_MAX_BYTES = 100 * 1024 * 1024  # 약 2시간. 녹음은 받아쓴 뒤 지운다
MAX_IMAGES = 4
OCR_CHARS = 2000  # 이미지 한 장에서 LLM에 넘기는 글자 수
ID_PATTERN = re.compile(r"^[0-9a-f]{32}\.(png|jpg|jpeg|bmp|webp|gif|m4a|mp3|wav|webm|ogg)$")
AUDIO_TOO_BIG = "100MB 넘는 녹음은 나눠서 올려 주세요"


class AttachmentError(Exception):
    """첨부할 수 없다. 메시지는 사용자에게 그대로 보인다."""


def _default_ocr():
    from fileflow.ocr import load_ocr  # 무거워서 쓸 때 불러온다

    return load_ocr()


class Attachments:
    def __init__(self, folder: Path, ocr: Callable = _default_ocr):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        self._ocr_loader, self._ocr = ocr, None

    def add(self, source: str) -> dict:
        """이미지를 복사하고 글자를 읽는다. {id, name, text, error}."""
        path = Path(source)
        audio = self._check(path.name, None)
        if not path.is_file():
            raise AttachmentError(f"파일이 없다: {source}")
        self._check(path.name, path.stat().st_size)
        stored = f"{uuid.uuid4().hex}{path.suffix.lower()}"
        shutil.copyfile(path, self.folder / stored)
        if audio:
            return self._remember({"id": stored, "name": path.name, "kind": "audio", "text": "", "error": None})
        text, error = self._read(self.folder / stored)
        return self._remember({"id": stored, "name": path.name, "kind": "image", "text": text, "error": error})

    def add_bytes(self, name: str, data: bytes, text: str = "", error: str | None = None) -> dict:
        """앱이 올린 이미지 내용을 저장한다(서버 호스트). 글자는 로컬 호스트가 이미 읽어 함께 보낸다."""
        name = re.split(r"[\\/]", name or "")[-1].strip() or "image"   # 경로가 붙어 오면 마지막 이름만
        audio = self._check(name, len(data))
        stored = f"{uuid.uuid4().hex}{Path(name).suffix.lower()}"
        (self.folder / stored).write_bytes(data)
        if audio:
            return self._remember({"id": stored, "name": name, "kind": "audio", "text": "", "error": None})
        return self._remember({"id": stored, "name": name, "kind": "image", "text": (text or "")[:20000], "error": error})

    def sweep_audio(self, max_age: float = 3600) -> int:
        """올렸지만 받아쓰지 않은 채 오래된 녹음을 지운다(보내기 실패 · 앱 종료). 지운 개수."""
        import time

        gone, now = 0, time.time()
        for meta in self.folder.glob("*.json"):
            try:
                info = json.loads(meta.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if info.get("kind") == "audio" and now - meta.stat().st_mtime > max_age:
                try:
                    self.remove(info["id"])
                    gone += 1
                except OSError:
                    pass
        return gone

    def remove(self, attachment_id: str) -> None:
        """첨부를 지운다(녹음은 받아쓴 뒤). 없으면 조용히 넘어간다."""
        path = self.path(attachment_id)
        if path is not None:
            path.unlink(missing_ok=True)
        if ID_PATTERN.match(attachment_id):
            (self.folder / f"{attachment_id}.json").unlink(missing_ok=True)

    @staticmethod
    def _check(name: str, size: int | None) -> bool:
        """첨부할 수 있는 종류 · 크기인지 본다. 녹음이면 True."""
        suffix = Path(name).suffix.lower()
        if suffix in AUDIO_EXT:
            if size is not None and size > AUDIO_MAX_BYTES:
                raise AttachmentError(AUDIO_TOO_BIG)
            return True
        if suffix not in IMAGE_EXT:
            raise AttachmentError(f"이미지나 녹음만 첨부할 수 있다: {name}")
        if size is not None and size > MAX_BYTES:
            raise AttachmentError(f"이미지가 너무 크다(15MB까지): {name}")
        return False

    def get(self, attachment_id: str) -> dict | None:
        """저장해 둔 첨부의 이름 · 글자. 없거나 모양이 틀리면 None."""
        if self.path(attachment_id) is None:
            return None
        meta = self.folder / f"{attachment_id}.json"
        return json.loads(meta.read_text(encoding="utf-8")) if meta.is_file() else None

    def _remember(self, info: dict) -> dict:
        (self.folder / f"{info['id']}.json").write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")
        return info

    def _read(self, path: Path) -> tuple[str, str | None]:
        from fileflow.ocr import OCRUnavailable

        if self._ocr is None:
            self._ocr = self._ocr_loader()
        if self._ocr is None:
            return "", "OCR(PaddleOCR)이 설치되지 않았다"
        try:
            return self._ocr.read(path.read_bytes()).strip(), None
        except OCRUnavailable as e:
            return "", str(e)

    def path(self, attachment_id: str) -> Path | None:
        if not ID_PATTERN.match(attachment_id):
            return None
        found = self.folder / attachment_id
        return found if found.is_file() else None


def image_note(images: list[dict]) -> str:
    """LLM에 붙이는 첨부 설명: 이미지마다 이름과 읽은 글자."""
    parts = []
    for i, image in enumerate(images, 1):
        if image.get("text"):
            parts.append(f"[첨부 이미지 {i}: {image['name']} — 이미지 속 글자(OCR)]\n{image['text'][:OCR_CHARS]}")
        else:
            reason = image.get("error") or "글자가 없다"
            parts.append(f"[첨부 이미지 {i}: {image['name']} — 글자를 읽지 못했다: {reason}]")
    return "\n\n".join(parts)


def content_for_llm(message: dict) -> str | None:
    content = message.get("content")
    notes = []
    if message.get("images"):
        notes.append(image_note(message["images"]))
    if message.get("transcript"):
        name = (message.get("audio") or {}).get("name", "녹음")
        notes.append(f"[첨부 녹음: {name} — 받아쓴 글, 앞의 [분:초]는 녹음 시각]\n{message['transcript']}")
    if not notes:
        return content
    note = "\n\n".join(notes)
    return f"{content}\n\n{note}" if content else note
