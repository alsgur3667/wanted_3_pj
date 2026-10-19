"""확장자 → 카테고리 분류 규칙.

순수 함수만 있다. 파일 시스템을 읽지도 쓰지도 않는다.
그래서 실제 파일 없이 문자열만으로 전부 테스트할 수 있다.
"""

from __future__ import annotations

from pathlib import Path

#: 어디에도 속하지 않는 파일이 가는 곳
OTHERS = "Others"

#: 카테고리별 확장자. 점 없이 소문자로만 적는다.
#: 여기 없는 확장자는 전부 OTHERS로 간다.
CATEGORY_EXTENSIONS: dict[str, frozenset[str]] = {
    "Images": frozenset(
        {"jpg", "jpeg", "png", "gif", "bmp", "webp", "svg", "heic", "heif", "tiff", "tif", "ico"}
    ),
    "Documents": frozenset(
        {
            "pdf", "doc", "docx", "xls", "xlsx", "ppt", "pptx",
            "txt", "md", "csv", "rtf", "odt", "ods", "odp", "hwp", "hwpx",
        }
    ),
    "Videos": frozenset({"mp4", "avi", "mkv", "mov", "wmv", "flv", "webm", "m4v", "mpg", "mpeg"}),
    "Audio": frozenset({"mp3", "wav", "flac", "aac", "ogg", "m4a", "wma", "opus"}),
    "Archives": frozenset({"zip", "rar", "7z", "tar", "gz", "bz2", "xz", "iso", "cab"}),
}

#: 미리보기 화면에 보여줄 순서. OTHERS는 항상 마지막.
CATEGORY_ORDER: tuple[str, ...] = (*CATEGORY_EXTENSIONS, OTHERS)


def _build_index() -> dict[str, str]:
    """확장자 → 카테고리 역인덱스를 한 번만 만든다.

    매번 모든 카테고리를 훑지 않기 위한 것이기도 하지만,
    더 중요한 이유는 같은 확장자가 두 카테고리에 들어간 실수를 여기서 잡기 위해서다.
    딕셔너리로 그냥 만들면 나중 것이 앞의 것을 조용히 덮어써서,
    분류가 틀렸는데 아무도 모르는 상태가 된다.
    """
    index: dict[str, str] = {}
    for category, extensions in CATEGORY_EXTENSIONS.items():
        for extension in extensions:
            if extension in index:
                raise ValueError(
                    f"확장자 {extension!r}가 {index[extension]}와 {category} 양쪽에 있다. "
                    f"한 곳에만 둬야 한다"
                )
            index[extension] = category
    return index


_EXTENSION_INDEX: dict[str, str] = _build_index()


def extension_of(name: str | Path) -> str:
    """파일명에서 확장자를 뽑는다. 점 없이 소문자로, 없으면 빈 문자열.

    pathlib 기준이라 아래가 전부 빈 문자열이다 (실측으로 확인).
      "noext"  ".gitignore"  "trailing."  "..."
    점으로 시작하는 파일(.gitignore)은 확장자가 아니라 이름 전체로 본다.

    "archive.tar.gz"는 마지막 것만 봐서 "gz"가 된다.
    gz 자체가 Archives라 결과는 같고, 복합 확장자를 따로 다루지 않는다.
    """
    return Path(str(name)).suffix.lower().lstrip(".")


def classify(name: str | Path) -> str:
    """파일명을 카테고리 이름으로 바꾼다. 모르는 확장자는 OTHERS."""
    return _EXTENSION_INDEX.get(extension_of(name), OTHERS)


def known_extensions() -> frozenset[str]:
    """분류 규칙에 등록된 전체 확장자. 테스트와 설정 화면에서 쓴다."""
    return frozenset(_EXTENSION_INDEX)
