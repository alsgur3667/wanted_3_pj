"""이미지 속 글자 읽기 — PaddleOCR PP-OCRv5(한국어).

PaddleOCR는 무겁다(설치 약 1GB, 처음 불러오는 데 수 초). 그래서 처음 쓸 때 한 번만 불러오고,
설치되지 않았으면 `OCRUnavailable`을 내서 이미지만 건너뛰게 한다. 나머지 색인은 계속된다.
"""

from __future__ import annotations

import os
from typing import Protocol


class OCRUnavailable(Exception):
    """OCR을 쓸 수 없다(설치 안 됨 · 불러오기 실패). 메시지는 사용자에게 그대로 보인다."""


class OCRReader(Protocol):
    def read(self, image: bytes) -> str: ...


class PaddleOCRReader:
    """PNG · JPG 바이트를 받아 읽은 글자를 줄 단위로 돌려준다."""

    def __init__(self, lang: str = "korean"):
        self.lang = lang
        self._engine = None

    def _load(self):
        if self._engine is None:
            # 불러올 때마다 모델 서버 연결을 확인하지 않는다(이미 받은 모델을 쓴다)
            os.environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")
            try:
                from paddleocr import PaddleOCR
            except ImportError as e:
                raise OCRUnavailable("OCR(PaddleOCR)이 설치되지 않았다: pip install paddlepaddle paddleocr") from e
            try:
                self._engine = PaddleOCR(
                    lang=self.lang,
                    # CPU에서 원본 크기로 검출하면 장당 14초쯤 걸린다. 긴 변을 736px로 줄이면 3초대이고
                    # 한국어 인식은 그대로다(모바일 검출 모델은 빠르지만 한국어를 거의 못 읽었다, 10/22 실측)
                    text_det_limit_side_len=736,
                    text_det_limit_type="max",
                    use_doc_orientation_classify=False,  # 문서 방향 · 휨 보정은 캡처에 필요 없고 느리다
                    use_doc_unwarping=False,
                    use_textline_orientation=False,
                    # Windows CPU에서 oneDNN 가속을 켜면 Paddle 3.x 새 실행기와 충돌한다(NotImplementedError)
                    enable_mkldnn=False,
                )
            except Exception as e:  # 모델 내려받기 실패 등
                raise OCRUnavailable(f"OCR 모델을 불러오지 못했다: {e}") from e
        return self._engine

    def read(self, image: bytes) -> str:
        import cv2
        import numpy as np

        engine = self._load()
        array = cv2.imdecode(np.frombuffer(image, np.uint8), cv2.IMREAD_COLOR)
        if array is None:
            raise OCRUnavailable("이미지를 열 수 없다")
        lines: list[str] = []
        for result in engine.predict(array):
            lines.extend(result["rec_texts"])
        return "\n".join(t for t in lines if t.strip())


_shared: PaddleOCRReader | None = None


def load_ocr() -> OCRReader | None:
    """설치돼 있으면 읽개를 돌려준다. 실제 모델은 처음 읽을 때 불러온다.
    모델이 무거워(메모리 수백 MB) 파일 색인과 채팅 첨부가 읽개 하나를 같이 쓴다."""
    global _shared
    try:
        import paddleocr  # noqa: F401
    except ImportError:
        return None
    if _shared is None:
        _shared = PaddleOCRReader()
    return _shared
