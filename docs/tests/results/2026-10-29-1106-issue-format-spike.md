# 이슈 형식 스파이크(0단계) — 2026-10-29-1106

커밋 `f8c6115` · 서버 Qwen3-VL-8B AWQ · KURE-v1. 시연 이슈는 형식으로 다시 쓴 초안(json 의 issues).

## 1. 빠진 정보 확인이 판단한 새 말의 종류(3번)

| 상황 | 3번의 종류 |
|---|---|
| 쿠폰 금액(첫 말) | bug · bug · bug |
| 사진 확대 | bug · bug · bug |
| 주문 번호 글씨 | bug · bug · bug |
| 주문 번호 버그 | bug · bug · bug |

## 2. 말과 이슈 «상세»의 임베딩 점수(굵게 = 정답 이슈)

| 상황 | #1 | #2 | #3 | #4 | #5 | #6 | #7 | #8 |
|---|---|---|---|---|---|---|---|---|
| 쿠폰 금액(첫 말) | 0.53 | **0.75** | 0.48 | 0.54 | 0.41 | 0.51 | 0.44 | 0.61 |
| 사진 확대 | 0.47 | 0.49 | **0.61** | 0.38 | 0.39 | 0.37 | 0.37 | 0.39 |
| 주문 번호 글씨 | 0.57 | 0.55 | 0.60 | **0.64** | 0.43 | 0.58 | 0.58 | 0.51 |
| 쿠폰 여러 장 | 0.51 | 0.57 | 0.48 | 0.53 | 0.50 | 0.49 | 0.49 | **0.78** |
| 자동 로그인 | 0.36 | 0.38 | 0.42 | 0.43 | **0.69** | 0.45 | 0.50 | 0.47 |
| 주문 번호 버그 | 0.47 | 0.50 | 0.48 | 0.61 | 0.44 | 0.51 | 0.42 | 0.47 |

## 2. 말과 이슈 «영역»의 임베딩 점수(굵게 = 정답 이슈)

| 상황 | #1 | #2 | #3 | #4 | #5 | #6 | #7 | #8 |
|---|---|---|---|---|---|---|---|---|
| 쿠폰 금액(첫 말) | 0.41 | **0.70** | 0.45 | 0.56 | 0.38 | 0.47 | 0.42 | 0.70 |
| 사진 확대 | 0.41 | 0.45 | **0.48** | 0.40 | 0.40 | 0.42 | 0.39 | 0.45 |
| 주문 번호 글씨 | 0.46 | 0.55 | 0.51 | **0.72** | 0.44 | 0.60 | 0.44 | 0.55 |
| 쿠폰 여러 장 | 0.47 | 0.67 | 0.43 | 0.47 | 0.48 | 0.44 | 0.45 | **0.67** |
| 자동 로그인 | 0.42 | 0.46 | 0.35 | 0.44 | **0.67** | 0.39 | 0.53 | 0.46 |
| 주문 번호 버그 | 0.39 | 0.49 | 0.47 | 0.67 | 0.39 | 0.49 | 0.34 | 0.49 |

## 3. 기준 문장 18개를 «상세»로 비교: 고른 기준값 **0.67**, 틀린 쌍 2개(범위 0.64 ~ 0.70)

| 기준값 | 놓침 | 잘못 짝지음 | 틀린 쌍 |
|---|---|---|---|
| 0.45 | 0 | 78 | P-request-1→#4, P-request-1→#6, P-request-1→#2, P-request-1→#3, P-request-1→#8, P-request-1→#1, S1-4→#3, S1-4→#7, S1-4→#6, S1-4→#1, S1-4→#2, S1-4→#8, S4-1→#2, S4-1→#4, S4-1→#1, S4-1→#5, S4-1→#7, S4-1→#6, S4-1→#3, coupon-shipping→#8, coupon-shipping→#6, coupon-shipping→#5, coupon-shipping→#4, coupon-shipping→#1, coupon-shipping→#3, coupon-shipping→#7, cart-total→#2, cart-total→#8, cart-total→#4, cart-total→#6, image-zoom→#7, image-zoom→#4, image-zoom→#6, image-zoom→#8, auto-login→#7, order-sort→#4, order-sort→#8, order-sort→#3, terms→#3, complete-color→#3, complete-color→#7, complete-color→#1, complete-color→#2, complete-color→#6, login-button→#5, login-button→#7, login-button→#1, pay-button→#1, pay-button→#2, pay-button→#3, pay-button→#4, pay-button→#8, pay-button→#7, pay-button→#5, pay-button→#6, search-empty→#1, dark-mode→#3, coupon-field→#8, coupon-field→#2, coupon-field→#1, coupon-field→#3, coupon-field→#7, coupon-field→#4, coupon-field→#5, review-photo→#3, cart-delete→#1, cart-delete→#3, cart-delete→#5, cart-delete→#2, cart-delete→#8, cart-delete→#6, order-cancel→#8, order-cancel→#6, order-cancel→#4, order-cancel→#7, order-cancel→#3, order-cancel→#1, order-cancel→#2 |
| 0.50 | 0 | 38 | P-request-1→#4, P-request-1→#6, S1-4→#3, S1-4→#7, S1-4→#6, S1-4→#1, S1-4→#2, S1-4→#8, S4-1→#2, S4-1→#4, S4-1→#1, coupon-shipping→#8, coupon-shipping→#6, coupon-shipping→#5, coupon-shipping→#4, coupon-shipping→#1, cart-total→#2, cart-total→#8, order-sort→#4, order-sort→#8, complete-color→#3, complete-color→#7, login-button→#5, pay-button→#1, pay-button→#2, coupon-field→#8, coupon-field→#2, coupon-field→#1, coupon-field→#3, coupon-field→#7, review-photo→#3, cart-delete→#1, cart-delete→#3, cart-delete→#5, order-cancel→#8, order-cancel→#6, order-cancel→#4, order-cancel→#7 |
| 0.55 | 0 | 17 | P-request-1→#4, S1-4→#3, S1-4→#7, S1-4→#6, S1-4→#1, S4-1→#2, coupon-shipping→#8, cart-total→#2, order-sort→#4, login-button→#5, pay-button→#1, coupon-field→#8, cart-delete→#1, order-cancel→#8, order-cancel→#6, order-cancel→#4, order-cancel→#7 |
| 0.60 | 1 | 4 | complete-color→#4, P-request-1→#4, S1-4→#3, coupon-shipping→#8, cart-delete→#1 |
| 0.65 | 2 | 0 | S1-4→#4, complete-color→#4 |
| 0.70 | 2 | 0 | S1-4→#4, complete-color→#4 |
