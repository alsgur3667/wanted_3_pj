"""화면 대조: 화면을 만드는 이슈는 실행기가 직접 찍은 그림을 기준 그림과 나란히 놓고 판정받는다(11/08 실시험 3).

11/08 실시험 3에서 원본은 비스듬히 내려다본 입체 사무실인데, 위에서 본 평면 상자 칸이 시험 · 리뷰 · 인수 시험을 모두 통과해 합쳐졌다.
시험은 그리기 호출 수만 셌고, 누구도 그림을 보지 않았다. 그래서 이슈 본문에 `## 화면 기준`을 두고 다음을 적게 한다.

    ## 화면 기준
    그림: orig-office.png, mock-history.png      ← 방향 참고 자료(.auto-ref/)의 그림 이름
    촬영: app/test_shots/office_shot_test.dart   ← 작업자가 쓰는 촬영 시험(패키지/test_shots/이름_shot_test.dart)
    - 바닥이 마름모 격자다                          ← 그림에서 같아야 할 점(2개 이상)

촬영 시험은 `flutter test` 기본 폴더(test/) 밖에 두어 프로젝트 시험에 끼지 않는다. 실행기가 깨끗한 폴더에서 작업자가 커밋한 PNG 를 지우고
`--update-goldens` 로 새로 찍는다. 작업자가 찍었다고 주장하는 그림은 믿지 않는다.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from agent_host.jobs import flutter_tests
from agent_host.jobs.proc import run_cmd

SCREEN_HEAD = "## 화면 기준"
IMAGE_EXT = (".png", ".jpg", ".jpeg", ".webp", ".gif")
MIN_POINTS = 2
SHOT_DIR = "test_shots"
_SHOT_PATH = re.compile(rf"^(?:[\w.-]+/)*{SHOT_DIR}/\w+_shot_test\.dart$")
_FONTS = (r"C:\Windows\Fonts\malgun.ttf", "/usr/share/fonts/truetype/nanum/NanumGothic.ttf", "/System/Library/Fonts/AppleSDGothicNeo.ttc")


@dataclass(frozen=True)
class ScreenSpec:
    refs: list[str]
    shot: str
    points: list[str]

    @property
    def package(self) -> str:
        head, _, _ = self.shot.rpartition(f"{SHOT_DIR}/")
        return head.rstrip("/") or "."

    @property
    def shot_name(self) -> str:
        return self.shot.rsplit("/", 1)[-1]


@dataclass
class ShotRun:
    ok: bool
    pngs: list[Path] = field(default_factory=list)
    output: str = ""


def _section(text: str) -> str | None:
    lines = (text or "").splitlines()
    for i, line in enumerate(lines):
        if line.strip() == SCREEN_HEAD:
            body = []
            for rest in lines[i + 1:]:
                if rest.startswith("## "):
                    break
                body.append(rest)
            return "\n".join(body)
    return None


def parse_screen_spec(issue: str) -> ScreenSpec | None:
    body = _section(issue)
    if body is None:
        return None
    refs, shot, points = [], "", []
    for line in body.splitlines():
        s = line.strip()
        if s.startswith("그림:"):
            refs += [x.strip().strip("`") for x in re.split(r"[,·]", s[3:]) if x.strip()]
        elif s.startswith("촬영:"):
            # 11/09 덩어리 11: 총괄이 경로 뒤에 «(… 로 방 전체를 찍는다)» 설명을 붙여 계획 전체가 거부됐다. 경로는 첫 낱말이다
            words = s[3:].split()
            shot = words[0].strip("`").replace("\\", "/") if words else ""
        elif s[:2] in ("- ", "* "):
            points.append(s[2:].strip())
    return ScreenSpec(refs, shot, points)


def spec_problem(spec: ScreenSpec, ref_names: set[str]) -> str | None:
    """문제 문장 또는 None. ref_names 는 방향 참고 자료의 파일 이름이다."""
    images = {n for n in ref_names if n.lower().endswith(IMAGE_EXT)}
    if not spec.refs:
        return f"`{SCREEN_HEAD}`에 `그림:` 줄이 없다. 참고 그림 가운데 대조할 것을 적는다: {', '.join(sorted(images)) or '(참고 그림 없음)'}"
    unknown = [r for r in spec.refs if r not in images]
    if unknown:
        return f"`{SCREEN_HEAD}`의 그림 {', '.join(unknown)} 은 참고 그림이 아니다. 고를 수 있는 그림: {', '.join(sorted(images)) or '(없음)'}"
    if not _SHOT_PATH.match(spec.shot):
        return f"`{SCREEN_HEAD}`의 `촬영:` 경로는 `패키지폴더/{SHOT_DIR}/이름_shot_test.dart` 꼴이어야 한다(지금: {spec.shot or '없음'})"
    if len(spec.points) < MIN_POINTS:
        return f"`{SCREEN_HEAD}`에 그림에서 같아야 할 점을 {MIN_POINTS}개 이상 `- ` 목록으로 적는다"
    return None


def shot_font() -> str | None:
    return next((f for f in _FONTS if os.path.exists(f)), None)


def run_shots(folder: Path, spec: ScreenSpec, timeout: float, flutter: list[str] | None = None, env=None) -> ShotRun:
    """깨끗한 폴더에서 촬영 시험을 돌려 새로 찍힌 PNG 를 모은다. 커밋돼 있던 PNG 는 먼저 지운다."""
    flutter = flutter or [flutter_tests.FLUTTER]
    package = Path(folder) / spec.package
    shots = package / SHOT_DIR
    if not (shots / spec.shot_name).exists():
        return ShotRun(False, [], f"촬영 시험 파일 {spec.shot} 이 커밋에 없다")
    for old in shots.rglob("*.png"):
        old.unlink()
    if not (package / ".dart_tool").exists():
        got = run_cmd([*flutter, "pub", "get"], cwd=package, timeout=timeout, env=env)
        if got.rc != 0:
            return ShotRun(False, [], "flutter pub get 실패: " + (got.out + got.err)[-1500:])
    r = run_cmd([*flutter, "test", f"{SHOT_DIR}/{spec.shot_name}", "--update-goldens", "--reporter", "json"], cwd=package, timeout=timeout, env=env)
    if r.timed_out:
        return ShotRun(False, [], f"촬영 시험이 {timeout:g}초 안에 끝나지 않았다")
    junit = flutter_tests.read_flutter_json(r.out)
    pngs = sorted(shots.rglob("*.png"))
    if not junit.readable or junit.total == 0:
        return ShotRun(False, pngs, "촬영 시험을 돌리지 못했다: " + (r.out + r.err)[-1500:])
    if junit.failed:
        return ShotRun(False, pngs, "촬영 시험 실패: " + ", ".join(junit.failed) + "\n" + (r.out + r.err)[-1200:])
    if not pngs:
        return ShotRun(False, [], f"촬영 시험은 통과했지만 {SHOT_DIR}/ 에 PNG 가 생기지 않았다. matchesGoldenFile('이름.png') 로 찍는다")
    return ShotRun(True, pngs, "")


_SKIP_PARTS = {".git", ".dart_tool", "build", ".auto-ref", "node_modules"}


def run_all_shots(folder: Path, timeout: float, flutter: list[str] | None = None, env=None) -> ShotRun | None:
    """덩어리 끝: 깨끗한 폴더에서 모든 촬영 시험을 패키지마다 한 번에 돌려 새 그림을 모은다. 촬영 시험이 없으면 None.
    11/09 실시험 3: 덩어리 리뷰가 커밋된 낡은 그림을 보았다. 일부가 실패해도 찍힌 그림은 돌려주고 실패를 output 에 적는다."""
    flutter = flutter or [flutter_tests.FLUTTER]
    folder = Path(folder)
    packages = sorted({t.parent.parent for t in folder.rglob(f"*_shot_test.dart")
                       if t.parent.name == SHOT_DIR and not _SKIP_PARTS & set(t.relative_to(folder).parts)})
    if not packages:
        return None
    pngs, problems = [], []
    for package in packages:
        where = package.relative_to(folder).as_posix()
        shots = package / SHOT_DIR
        for old in shots.rglob("*.png"):
            old.unlink()
        if not (package / ".dart_tool").exists():
            got = run_cmd([*flutter, "pub", "get"], cwd=package, timeout=timeout, env=env)
            if got.rc != 0:
                problems.append(f"{where}: flutter pub get 실패: " + (got.out + got.err)[-800:])
                continue
        r = run_cmd([*flutter, "test", SHOT_DIR, "--update-goldens", "--reporter", "json"], cwd=package, timeout=timeout, env=env)
        found = sorted(shots.rglob("*.png"))
        pngs += found
        if r.timed_out:
            problems.append(f"{where}: 촬영 시험이 {timeout:g}초 안에 끝나지 않았다")
            continue
        junit = flutter_tests.read_flutter_json(r.out)
        if not junit.readable or junit.total == 0:
            problems.append(f"{where}: 촬영 시험을 돌리지 못했다: " + (r.out + r.err)[-800:])
        elif junit.failed:
            problems.append(f"{where}: 촬영 시험 실패: " + ", ".join(junit.failed))
    return ShotRun(not problems and bool(pngs), pngs, "\n".join(problems))


def shot_rules(spec: ScreenSpec, ref_folder: str) -> str:
    """작업자에게 주는 촬영 규칙. 이슈의 기준 점을 그대로 붙인다."""
    refs = ", ".join(f"{ref_folder}/{r}" for r in spec.refs)
    points = "\n".join(f"- {p}" for p in spec.points)
    return (
        f"\n이 이슈에는 `{SCREEN_HEAD}`이 있다. 실행기가 깨끗한 폴더에서 `{spec.shot}` 를 `flutter test {SHOT_DIR}/{spec.shot_name} --update-goldens` "
        f"(폴더 {spec.package})로 돌려 나온 PNG 를 기준 그림({refs})과 나란히 놓고 판정자가 본다. 다르면 이 단계에서 돌려보낸다.\n"
        f"- 이 파일을 만들거나 고쳐 앱이 실제로 쓰는 화면 위젯을 예시 자료로 띄우고 `await expectLater(find.byType(<화면 위젯>), matchesGoldenFile('<이름>.png'))` 로 찍는다. "
        "따로 만든 그림이나 이미지 파일을 찍지 않는다.\n"
        "- 화면 크기를 기준 그림의 비율에 맞춘다(예: `tester.view.physicalSize = const Size(1600, 1000); tester.view.devicePixelRatio = 1;`, 끝나면 reset).\n"
        "- 글자가 보이게 `setUpAll` 에서 환경 변수 `AUTO_SHOT_FONT` 의 글꼴 파일을 앱 테마의 fontFamily 이름과 'Roboto' 두 이름으로 올린다"
        "(`for (final f in ['<테마 글꼴>', 'Roboto']) await (FontLoader(f)..addFont(Future.value(ByteData.sublistView(File(path).readAsBytesSync())))).load();`). "
        "변수가 없으면 건너뛴다. 안 올리면 글자가 네모로 찍힌다.\n"
        f"- PNG 는 커밋하지 않는다. 실행기가 지우고 새로 찍는다. {SHOT_DIR}/ 는 `flutter test` 기본 폴더 밖이라 프로젝트 시험에 끼지 않는다.\n"
        f"- 구현한 뒤 직접 촬영 시험을 돌려 나온 PNG 를 Read 로 열고, 기준 그림과 비교해 아래 점이 모두 같아질 때까지 고친다:\n{points}\n")


# 11/09 실시험 3: 판정자가 기준 그림 속 고양이(가로 45px)의 자세를 덩어리마다 반대로 읽었다(엎드림 ↔ 앉음).
# 큰 그림 한 장은 판정 모델이 줄여서 보므로, 겹쳐 자른 조각을 키워 작은 물건을 따로 보게 한다
ZOOM_GRID = 3
ZOOM_SPAN = 0.4       # 조각 하나가 덮는 가로 · 세로 비율. 이웃 조각과 겹쳐 경계에 걸린 물건도 한 조각에 다 든다
ZOOM_LONG = 1500      # 키운 조각의 긴 변(px)
ZOOM_MAX = 3.0


def zoom_tiles(src: Path, out_dir: Path, prefix: str) -> list[Path]:
    """그림을 3×3 으로 겹쳐 잘라 키운 조각을 `<prefix>-<행><열>.png` 로 쓴다(행 1 이 위, 열 1 이 왼쪽). 그림을 열 수 없으면 빈 목록이다."""
    try:
        from PIL import Image
        img = Image.open(src)
        img.load()
    except Exception:     # 그림이 아니거나(가짜 · 깨진 파일) Pillow 가 없다. 조각 없이 원래 그림으로 판정한다
        return []
    img = img.convert("RGB")
    w, h = img.size
    tw, th = max(1, round(w * ZOOM_SPAN)), max(1, round(h * ZOOM_SPAN))
    scale = max(1.0, min(ZOOM_MAX, ZOOM_LONG / max(tw, th)))
    step_x, step_y = (w - tw) / (ZOOM_GRID - 1), (h - th) / (ZOOM_GRID - 1)
    out_dir.mkdir(parents=True, exist_ok=True)
    made = []
    for r in range(ZOOM_GRID):
        for c in range(ZOOM_GRID):
            x, y = round(c * step_x), round(r * step_y)
            tile = img.crop((x, y, x + tw, y + th)).resize((round(tw * scale), round(th * scale)), Image.LANCZOS)
            path = out_dir / f"{prefix}-{r + 1}{c + 1}.png"
            tile.save(path)
            made.append(path)
    return made


def zoom_room(room: Path) -> bool:
    """판정 방의 ref/ 와 shot/ 그림을 조각내 zoom/ 에 둔다. 조각을 하나라도 만들었으면 참이다."""
    made = False
    for kind in ("ref", "shot"):
        for p in sorted((room / kind).rglob("*")) if (room / kind).exists() else []:
            if p.is_file() and p.suffix.lower() in IMAGE_EXT:
                name = p.relative_to(room / kind).with_suffix("").as_posix().replace("/", "-")
                made = bool(zoom_tiles(p, room / "zoom", f"{kind}-{name}")) or made
    return made
