"""시연용 가상 팀(쇼핑앱팀) GitHub 저장소에 예시 파일 · 이슈 · PR을 넣는다.

PRD 4절 «쇼핑앱팀 매니저의 하루»를 시연하려면, 매니저가 찾아볼 지난 기록(닫힌 비슷한 버그 · 회의 결정 ·
리뷰 대기 PR)이 저장소에 있어야 한다. 이 스크립트가 그 기록을 만든다.

    python scripts/seed_demo_repo.py --repo alsgur3667/shopping-app-demo [--dry-run]

- 저장소는 먼저 빈 채로 만들어 둔다(`gh repo create alsgur3667/shopping-app-demo --private`). README도 이 스크립트가 넣는다.
- 이미 있는 파일 · 이슈 · PR은 제목(경로)이 같으면 건너뛴다. 여러 번 돌려도 중복이 생기지 않는다.
- 새 저장소는 이슈 번호가 1번부터라 PRD의 #31 · #42 같은 번호와 다르다. PR 본문은 `{이슈:제목}`으로 적고 번호는 넣을 때 채운다.

필요: gh CLI 로그인(저장소 쓰기 권한).
"""

from __future__ import annotations

import argparse
import base64
import json
import re
import subprocess
import sys
from dataclasses import dataclass, field

DEFAULT_REPO = "alsgur3667/shopping-app-demo"


class SeedError(Exception):
    """사용자에게 그대로 보여 줄 수 있는 오류."""


# ---------- 시연 데이터 ----------

CHECKOUT_JS = """\
// 결제 금액 계산. 쿠폰은 한 주문에 1장만 쓴다(10/20 주간 회의 결정).
export const SHIPPING_FEE = 3000;
export const FREE_SHIPPING_FROM = 50000;

export function subtotal(cart) {
  return cart.reduce((sum, item) => sum + item.price * item.qty, 0);
}

export function discount(amount, coupon) {
  if (!coupon) return 0;
  if (coupon.type === "percent") return Math.floor((amount * coupon.value) / 100);
  return Math.min(coupon.value, amount);
}

export function total(cart, coupon) {
  const items = subtotal(cart);
  // 할인은 상품 금액에만 적용한다. 배송비는 할인하지 않는다(#2)
  const shipping = items >= FREE_SHIPPING_FROM ? 0 : SHIPPING_FEE;
  return items - discount(items, coupon) + shipping;
}
"""

CART_JS = """\
// 장바구니 상태. 수량이 바뀌면 합계를 바로 다시 그린다.
const listeners = [];

export function onChange(fn) {
  listeners.push(fn);
}

export function setQty(cart, id, qty) {
  const next = cart.map((item) => (item.id === id ? { ...item, qty: Math.max(1, qty) } : item));
  listeners.forEach((fn) => fn(next));
  return next;
}
"""

ORDERS_JS = """\
// 주문 내역 목록.
export function listOrders(orders) {
  return orders;
}
"""

ORDERS_SORT_JS = """\
// 주문 내역 목록. 최신순 · 금액순으로 정렬할 수 있다.
export const SORTS = {
  latest: (a, b) => b.orderedAt.localeCompare(a.orderedAt),
  amount: (a, b) => b.total - a.total,
};

export function listOrders(orders, sort = "latest") {
  return [...orders].sort(SORTS[sort] ?? SORTS.latest);
}
"""

README_MD = """\
# 쇼핑앱 (시연용 가상 팀)

AI Agency 시연에 쓰는 **가상의 쇼핑 앱 팀** 저장소다. 실제 서비스가 아니다.

| 구성원 | 직군 | 쓰는 작업 도구 |
|---|---|---|
| 지수 | 기획 | Notion |
| 현우 | 개발 | GitHub |
| 서연 | 디자인 | Slack |

- 코드: `app/` — 장바구니 · 결제 금액 · 주문 내역
- 회의록: `docs/meetings/`
- 이번 목표: 마일스톤 «금요일 배포»
"""

MEETING_MD = """\
# 주간 회의 — 2026-10-20

참석: 지수(기획) · 현우(개발) · 서연(디자인)

## 결정

1. 쿠폰은 한 주문에 **1장만** 쓴다. 여러 장 같이 쓰려면 할인 계산을 새로 짜야 해서 이번 배포에서 뺀다.
2. 이번 배포는 **금요일(10/30)** 에 한다.

## 보류

- 쿠폰 여러 장 같이 쓰기 — 다음 회의 안건(#8)

## 할 일

- [ ] 현우: 주문 내역 정렬 옵션(#6)
- [ ] 서연: 결제 완료 화면 시안(#4)
- [ ] 지수: 상품 상세 이미지 확대 요구 정리(#3)
"""

DEMO = {
    "files": {
        "README.md": README_MD,
        "app/checkout.js": CHECKOUT_JS,
        "app/cart.js": CART_JS,
        "app/orders.js": ORDERS_JS,
        "docs/meetings/2026-10-20-weekly.md": MEETING_MD,
    },
    "labels": [
        {"name": "버그", "color": "d73a4a", "description": "의도와 다르게 동작한다"},
        {"name": "기능", "color": "0e8a16", "description": "새 기능 · 개선"},
        {"name": "디자인", "color": "a2eeef", "description": "화면 · 시안"},
        {"name": "문서", "color": "0075ca", "description": "문구 · 문서"},
        {"name": "보류", "color": "fbca04", "description": "회의에서 미룬 것"},
    ],
    "milestone": {"title": "금요일 배포", "due_on": "2026-10-30T09:00:00Z",
                  "description": "10/20 주간 회의에서 정한 배포"},
    # 순서대로 만든다. 새 저장소면 번호가 1번부터 이 순서로 붙는다(회의록의 #번호와 맞음)
    "issues": [
        {"title": "장바구니에서 수량을 바꾸면 합계가 바로 안 바뀜", "labels": ["버그"], "state": "closed",
         "body": "수량 +/- 를 눌러도 합계가 새로 고침 전까지 그대로다.\n\n- 기기: iPhone 13, 안드로이드 둘 다\n- 빈도: 항상"},
        {"title": "쿠폰을 쓰면 배송비까지 할인됨", "labels": ["버그"], "state": "closed",
         "body": "10% 쿠폰을 쓰면 배송비 3,000원에도 10%가 빠진다. 할인은 상품 금액에만 적용해야 한다.\n\n"
                 "- 원인: `total()`이 배송비를 더한 뒤에 할인을 계산\n- 수정: 상품 금액에만 할인, 배송비는 따로 더함"},
        {"title": "상품 상세 이미지를 눌러서 확대하고 싶음", "labels": ["기능"], "milestone": True,
         "body": "상품 사진이 작아서 옷감이 잘 안 보인다는 고객 문의가 많다. 사진을 누르면 크게 보고 넘겨 볼 수 있으면 좋겠다."},
        {"title": "결제 완료 화면 디자인 개선", "labels": ["디자인"], "milestone": True,
         "body": "결제 완료 후 주문 번호 · 도착 예정일이 한눈에 안 들어온다. 시안 두 개를 Slack #디자인에 올릴 예정."},
        {"title": "로그인 유지(자동 로그인)", "labels": ["기능"],
         "body": "앱을 다시 열 때마다 로그인해야 한다는 의견. 이번 배포 범위는 아니다."},
        {"title": "주문 내역을 최신순 · 금액순으로 정렬", "labels": ["기능"], "milestone": True,
         "body": "주문이 많은 고객은 예전 주문을 찾기 어렵다. 최신순(기본) · 금액순 정렬을 넣는다."},
        {"title": "회원가입 약관 문구 정리", "labels": ["문서"], "state": "closed",
         "body": "약관 동의 화면의 문구가 길고 어려워서 쉬운 말로 줄였다."},
        {"title": "쿠폰 여러 장 같이 쓰기", "labels": ["기능", "보류"],
         "body": "쿠폰 두 장(배송비 쿠폰 + 10% 쿠폰)을 같이 쓰고 싶다는 요청.\n\n"
                 "10/20 회의에서 «한 주문에 1장만»으로 정했다. 여러 장을 쓰려면 할인 순서 · 중복 규칙을 새로 짜야 한다. 다음 회의 안건."},
    ],
    "pulls": [
        {"title": "장바구니 수량을 바꾸면 합계를 바로 다시 그림", "branch": "fix/cart-total", "merge": True,
         "files": {"app/cart.js": CART_JS + "\nexport const REDRAW_ON_QTY = true;\n"},
         "body": "{이슈:장바구니에서 수량을 바꾸면 합계가 바로 안 바뀜} 수정. 수량이 바뀌면 구독자에게 새 장바구니를 넘긴다."},
        {"title": "주문 내역 정렬 옵션(최신순 · 금액순)", "branch": "feat/order-sort",
         "files": {"app/orders.js": ORDERS_SORT_JS},
         "body": "Closes {이슈:주문 내역을 최신순 · 금액순으로 정렬}\n\n- 기본은 최신순\n- 알 수 없는 값이 오면 최신순\n\n리뷰 부탁드려요."},
    ],
}


# ---------- 계획 (순수 함수) ----------

@dataclass
class State:
    """저장소에 이미 있는 것."""
    files: set = field(default_factory=set)
    milestone: bool = False
    issues: dict = field(default_factory=dict)  # 제목 → 번호
    pulls: set = field(default_factory=set)  # 제목


def plan(spec: dict, state: State) -> list[tuple[str, dict]]:
    """만들 것을 순서대로. 파일 → 라벨 → 마일스톤 → 이슈 → PR(이슈 번호가 있어야 본문을 채운다)."""
    steps: list[tuple[str, dict]] = []
    steps += [("file", {"path": p, "content": c}) for p, c in spec["files"].items() if p not in state.files]
    steps += [("label", lb) for lb in spec["labels"]]
    if not state.milestone:
        steps.append(("milestone", spec["milestone"]))
    steps += [("issue", i) for i in spec["issues"] if i["title"] not in state.issues]
    steps += [("pull", p) for p in spec["pulls"] if p["title"] not in state.pulls]
    return steps


def fill_refs(body: str, numbers: dict) -> str:
    """`{이슈:제목}`을 `#번호`로."""
    def one(m):
        title = m.group(1)
        if title not in numbers:
            raise SeedError(f"PR 본문이 없는 이슈를 가리킨다: {title}")
        return f"#{numbers[title]}"
    return re.sub(r"\{이슈:([^}]+)\}", one, body)


# ---------- gh 호출 ----------

def gh(*args: str, ok_fail: bool = False) -> str:
    run = subprocess.run(["gh", *args], capture_output=True, text=True, encoding="utf-8")
    if run.returncode != 0 and not ok_fail:
        raise SeedError(f"gh {' '.join(args[:3])} 실패: {run.stderr.strip()}")
    return run.stdout if run.returncode == 0 else ""


def put_file(repo: str, path: str, content: str, message: str, branch: str | None = None) -> None:
    ref = f"?ref={branch}" if branch else ""
    sha = gh("api", f"repos/{repo}/contents/{path}{ref}", "--jq", ".sha", ok_fail=True).strip()
    args = ["api", "-X", "PUT", f"repos/{repo}/contents/{path}", "-f", f"message={message}",
            "-f", f"content={base64.b64encode(content.encode('utf-8')).decode()}"]
    if branch:
        args += ["-f", f"branch={branch}"]
    if sha:
        args += ["-f", f"sha={sha}"]
    gh(*args)


def read_state(repo: str, spec: dict) -> State:
    files = {p for p in spec["files"] if gh("api", f"repos/{repo}/contents/{p}", "--jq", ".sha", ok_fail=True).strip()}
    titles = json.loads(gh("api", f"repos/{repo}/milestones?state=all", "--jq", "[.[].title]"))
    issues = json.loads(gh("issue", "list", "-R", repo, "--state", "all", "--limit", "200", "--json", "number,title"))
    pulls = json.loads(gh("pr", "list", "-R", repo, "--state", "all", "--limit", "200", "--json", "title"))
    return State(files=files, milestone=spec["milestone"]["title"] in titles,
                 issues={i["title"]: i["number"] for i in issues}, pulls={p["title"] for p in pulls})


def apply(repo: str, spec: dict, state: State, step: tuple[str, dict]) -> str:
    kind, s = step
    if kind == "file":
        put_file(repo, s["path"], s["content"], f"docs: {s['path']} 추가")
        return s["path"]
    if kind == "label":
        gh("label", "create", s["name"], "-R", repo, "--color", s["color"], "--description", s["description"], "--force")
        return s["name"]
    if kind == "milestone":
        gh("api", f"repos/{repo}/milestones", "-f", f"title={s['title']}", "-f", f"due_on={s['due_on']}",
           "-f", f"description={s['description']}")
        return s["title"]
    if kind == "issue":
        args = ["issue", "create", "-R", repo, "-t", s["title"], "-b", s["body"]]
        for lb in s["labels"]:
            args += ["-l", lb]
        if s.get("milestone"):
            args += ["-m", spec["milestone"]["title"]]
        number = int(gh(*args).strip().rsplit("/", 1)[-1])
        state.issues[s["title"]] = number
        if s.get("state") == "closed":
            gh("issue", "close", str(number), "-R", repo, "-r", "completed")
        return f"#{number} {s['title']}"
    if kind == "pull":
        body = fill_refs(s["body"], state.issues)
        main_sha = gh("api", f"repos/{repo}/git/ref/heads/main", "--jq", ".object.sha").strip()
        gh("api", f"repos/{repo}/git/refs", "-f", f"ref=refs/heads/{s['branch']}", "-f", f"sha={main_sha}", ok_fail=True)
        for path, content in s["files"].items():
            put_file(repo, path, content, s["title"], branch=s["branch"])
        url = gh("pr", "create", "-R", repo, "-B", "main", "-H", s["branch"], "-t", s["title"], "-b", body).strip()
        if s.get("merge"):
            gh("pr", "merge", url, "-R", repo, "--merge", "--delete-branch")
        return url
    raise SeedError(f"모르는 단계: {kind}")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--repo", default=DEFAULT_REPO)
    p.add_argument("--dry-run", action="store_true", help="만들 것만 보여 주고 바꾸지 않는다")
    a = p.parse_args(argv)
    try:
        state = read_state(a.repo, DEMO)
        steps = plan(DEMO, state)
        for step in steps:
            name = step[1].get("title") or step[1].get("path") or step[1].get("name")
            if a.dry_run:
                print(f"[계획] {step[0]}: {name}")
            else:
                print(f"[완료] {step[0]}: {apply(a.repo, DEMO, state, step)}")
    except SeedError as e:
        print(f"오류: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
