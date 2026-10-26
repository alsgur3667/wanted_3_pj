"""시연용 버그 캡처 3장을 그린다(가상 쇼핑앱 화면). 채팅에 붙여 OCR · 이슈 초안을 보여 줄 때 쓴다.

    python scripts/make_demo_captures.py   # → docs/demo/captures/*.png

실제 앱 화면이 아니라 그림이다. 글자는 OCR이 읽을 수 있게 크고 또렷하게 그린다. 맑은 고딕(Windows 글꼴)이 필요하다.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

OUT = Path(__file__).resolve().parent.parent / "docs" / "demo" / "captures"
FONT = "C:/Windows/Fonts/malgun.ttf"
BOLD = "C:/Windows/Fonts/malgunbd.ttf"
W, H = 720, 1280
INK, SUB, LINE, RED, BLUE = "#1f2328", "#6e7781", "#d0d7de", "#cf222e", "#0969da"


def font(size: int, bold: bool = False):
    return ImageFont.truetype(BOLD if bold else FONT, size)


def phone(title: str) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)
    d.text((32, 20), "9:41", font=font(26, True), fill=INK)
    d.rectangle([0, 80, W, 180], fill="#f6f8fa")
    d.text((32, 108), "‹", font=font(48), fill=INK)
    d.text((90, 108), title, font=font(40, True), fill=INK)
    return img, d


def row(d, y: int, left: str, right: str, color: str = INK, bold: bool = False) -> None:
    d.text((48, y), left, font=font(34, bold), fill=color)
    f = font(34, bold)
    d.text((W - 48 - d.textlength(right, font=f), y), right, font=f, fill=color)


def checkout() -> Image.Image:
    # 5,000원 쿠폰인데 10,000원이 빠진다(쿠폰이 두 번 적용)
    img, d = phone("주문 / 결제")
    d.text((48, 220), "니트 가디건 (아이보리, M) × 1", font=font(32), fill=INK)
    d.line([48, 300, W - 48, 300], fill=LINE, width=2)
    row(d, 340, "상품 금액", "32,000원")
    row(d, 410, "쿠폰 할인 (5,000원 쿠폰)", "-10,000원", RED)
    row(d, 480, "배송비", "3,000원")
    d.line([48, 560, W - 48, 560], fill=LINE, width=2)
    row(d, 600, "최종 결제 금액", "25,000원", INK, True)
    d.rounded_rectangle([48, 1120, W - 48, 1220], 16, fill=BLUE)
    d.text((W // 2, 1170), "25,000원 결제하기", font=font(36, True), fill="white", anchor="mm")
    return img


def product() -> Image.Image:
    img, d = phone("상품 상세")
    d.rectangle([240, 220, 480, 460], fill="#e6e1d6", outline=LINE, width=2)
    d.text((360, 340), "사진", font=font(30), fill=SUB, anchor="mm")
    d.text((48, 500), "니트 가디건", font=font(40, True), fill=INK)
    d.text((48, 560), "32,000원", font=font(36, True), fill=INK)
    d.text((48, 640), "사진을 눌러도 커지지 않아요", font=font(32), fill=RED)
    d.text((48, 690), "소재: 울 30% · 아크릴 70%", font=font(30), fill=SUB)
    return img


def orders() -> Image.Image:
    img, d = phone("주문 내역")
    d.text((W // 2, 520), "!", font=font(96, True), fill=RED, anchor="mm")
    d.text((W // 2, 640), "주문 내역을 불러오지 못했어요", font=font(36, True), fill=INK, anchor="mm")
    d.text((W // 2, 700), "잠시 후 다시 시도해 주세요 (오류 코드 E-503)", font=font(28), fill=SUB, anchor="mm")
    d.rounded_rectangle([200, 780, W - 200, 860], 16, outline=BLUE, width=3)
    d.text((W // 2, 820), "다시 시도", font=font(32, True), fill=BLUE, anchor="mm")
    return img


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for name, draw in [("01-checkout-coupon.png", checkout), ("02-product-image.png", product),
                       ("03-orders-error.png", orders)]:
        draw().save(OUT / name)
        print(OUT / name)


if __name__ == "__main__":
    main()
