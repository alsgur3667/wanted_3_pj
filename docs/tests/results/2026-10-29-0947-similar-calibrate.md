# 비슷한 이슈 기준값 — 2026-10-29-0947

조건: KURE-v1(팀 서버 embed), 이슈 쪽은 제목만, 커밋 `2923da2`, 정답 `docs/tests/similar/pairs.yaml`(18개)

고른 기준값: **0.70** (틀린 쌍 1개, 같은 수로 틀리는 범위 0.70 ~ 0.70)

| 기준값 | 놓침 | 잘못 짝지음 | 말 전체가 맞음 | 틀린 쌍 |
|---|---|---|---|---|
| 0.50 | 0 | 31 | 6 / 18 | P-request-1→#4, P-request-1→#6, S1-4→#6, S1-4→#1, S1-4→#7, S1-4→#2, S1-4→#3, S4-1→#2, S4-1→#3, S4-1→#1, coupon-shipping→#8, coupon-shipping→#3, cart-total→#8, cart-total→#6, image-zoom→#4, terms→#8, login-button→#5, pay-button→#4, pay-button→#1, pay-button→#3, coupon-field→#8, coupon-field→#2, coupon-field→#4, coupon-field→#1, cart-delete→#1, cart-delete→#2, cart-delete→#8, order-cancel→#4, order-cancel→#6, order-cancel→#2, order-cancel→#7 |
| 0.51 | 0 | 25 | 7 / 18 | P-request-1→#4, P-request-1→#6, S1-4→#6, S1-4→#1, S1-4→#7, S1-4→#2, S1-4→#3, S4-1→#2, S4-1→#3, S4-1→#1, coupon-shipping→#8, coupon-shipping→#3, cart-total→#8, image-zoom→#4, login-button→#5, pay-button→#4, pay-button→#1, coupon-field→#8, coupon-field→#2, coupon-field→#4, coupon-field→#1, cart-delete→#1, order-cancel→#4, order-cancel→#6, order-cancel→#2 |
| 0.52 | 0 | 17 | 8 / 18 | P-request-1→#4, P-request-1→#6, S1-4→#6, S1-4→#1, S4-1→#2, S4-1→#3, coupon-shipping→#8, image-zoom→#4, login-button→#5, pay-button→#4, pay-button→#1, coupon-field→#8, coupon-field→#2, coupon-field→#4, cart-delete→#1, order-cancel→#4, order-cancel→#6 |
| 0.53 | 0 | 13 | 9 / 18 | P-request-1→#4, S1-4→#6, S4-1→#2, S4-1→#3, coupon-shipping→#8, login-button→#5, pay-button→#4, pay-button→#1, coupon-field→#8, coupon-field→#2, cart-delete→#1, order-cancel→#4, order-cancel→#6 |
| 0.54 | 0 | 12 | 9 / 18 | P-request-1→#4, S1-4→#6, S4-1→#2, coupon-shipping→#8, login-button→#5, pay-button→#4, pay-button→#1, coupon-field→#8, coupon-field→#2, cart-delete→#1, order-cancel→#4, order-cancel→#6 |
| 0.55 | 0 | 10 | 9 / 18 | P-request-1→#4, S1-4→#6, S4-1→#2, coupon-shipping→#8, login-button→#5, pay-button→#4, coupon-field→#8, coupon-field→#2, cart-delete→#1, order-cancel→#4 |
| 0.56 | 0 | 10 | 9 / 18 | P-request-1→#4, S1-4→#6, S4-1→#2, coupon-shipping→#8, login-button→#5, pay-button→#4, coupon-field→#8, coupon-field→#2, cart-delete→#1, order-cancel→#4 |
| 0.57 | 0 | 10 | 9 / 18 | P-request-1→#4, S1-4→#6, S4-1→#2, coupon-shipping→#8, login-button→#5, pay-button→#4, coupon-field→#8, coupon-field→#2, cart-delete→#1, order-cancel→#4 |
| 0.58 | 0 | 8 | 10 / 18 | P-request-1→#4, S1-4→#6, S4-1→#2, coupon-shipping→#8, login-button→#5, pay-button→#4, coupon-field→#8, cart-delete→#1 |
| 0.59 | 0 | 8 | 10 / 18 | P-request-1→#4, S1-4→#6, S4-1→#2, coupon-shipping→#8, login-button→#5, pay-button→#4, coupon-field→#8, cart-delete→#1 |
| 0.60 | 0 | 7 | 11 / 18 | P-request-1→#4, S1-4→#6, S4-1→#2, coupon-shipping→#8, pay-button→#4, coupon-field→#8, cart-delete→#1 |
| 0.61 | 0 | 5 | 13 / 18 | S4-1→#2, coupon-shipping→#8, pay-button→#4, coupon-field→#8, cart-delete→#1 |
| 0.62 | 0 | 4 | 14 / 18 | S4-1→#2, coupon-shipping→#8, pay-button→#4, cart-delete→#1 |
| 0.63 | 1 | 3 | 14 / 18 | auto-login→#5, S4-1→#2, coupon-shipping→#8, cart-delete→#1 |
| 0.64 | 1 | 3 | 14 / 18 | auto-login→#5, S4-1→#2, coupon-shipping→#8, cart-delete→#1 |
| 0.65 | 1 | 3 | 14 / 18 | auto-login→#5, S4-1→#2, coupon-shipping→#8, cart-delete→#1 |
| 0.66 | 1 | 2 | 15 / 18 | auto-login→#5, S4-1→#2, coupon-shipping→#8 |
| 0.67 | 1 | 2 | 15 / 18 | auto-login→#5, S4-1→#2, coupon-shipping→#8 |
| 0.68 | 1 | 2 | 15 / 18 | auto-login→#5, S4-1→#2, coupon-shipping→#8 |
| 0.69 | 1 | 1 | 16 / 18 | auto-login→#5, coupon-shipping→#8 |
| 0.70 | 1 | 0 | 17 / 18 | auto-login→#5 |
| 0.71 | 2 | 0 | 16 / 18 | S1-4→#4, auto-login→#5 |
| 0.72 | 2 | 0 | 16 / 18 | S1-4→#4, auto-login→#5 |
| 0.73 | 3 | 0 | 15 / 18 | S1-4→#4, auto-login→#5, complete-color→#4 |
| 0.74 | 4 | 0 | 14 / 18 | S1-4→#4, auto-login→#5, order-sort→#6, complete-color→#4 |
| 0.75 | 5 | 0 | 13 / 18 | S1-4→#4, image-zoom→#3, auto-login→#5, order-sort→#6, complete-color→#4 |
| 0.76 | 5 | 0 | 13 / 18 | S1-4→#4, image-zoom→#3, auto-login→#5, order-sort→#6, complete-color→#4 |
| 0.77 | 5 | 0 | 13 / 18 | S1-4→#4, image-zoom→#3, auto-login→#5, order-sort→#6, complete-color→#4 |
| 0.78 | 6 | 0 | 12 / 18 | S1-4→#4, image-zoom→#3, auto-login→#5, order-sort→#6, terms→#7, complete-color→#4 |
| 0.79 | 6 | 0 | 12 / 18 | S1-4→#4, image-zoom→#3, auto-login→#5, order-sort→#6, terms→#7, complete-color→#4 |
| 0.80 | 6 | 0 | 12 / 18 | S1-4→#4, image-zoom→#3, auto-login→#5, order-sort→#6, terms→#7, complete-color→#4 |
| 0.81 | 6 | 0 | 12 / 18 | S1-4→#4, image-zoom→#3, auto-login→#5, order-sort→#6, terms→#7, complete-color→#4 |
| 0.82 | 6 | 0 | 12 / 18 | S1-4→#4, image-zoom→#3, auto-login→#5, order-sort→#6, terms→#7, complete-color→#4 |
| 0.83 | 6 | 0 | 12 / 18 | S1-4→#4, image-zoom→#3, auto-login→#5, order-sort→#6, terms→#7, complete-color→#4 |
| 0.84 | 6 | 0 | 12 / 18 | S1-4→#4, image-zoom→#3, auto-login→#5, order-sort→#6, terms→#7, complete-color→#4 |
| 0.85 | 6 | 0 | 12 / 18 | S1-4→#4, image-zoom→#3, auto-login→#5, order-sort→#6, terms→#7, complete-color→#4 |
| 0.86 | 6 | 0 | 12 / 18 | S1-4→#4, image-zoom→#3, auto-login→#5, order-sort→#6, terms→#7, complete-color→#4 |
| 0.87 | 6 | 0 | 12 / 18 | S1-4→#4, image-zoom→#3, auto-login→#5, order-sort→#6, terms→#7, complete-color→#4 |
| 0.88 | 6 | 0 | 12 / 18 | S1-4→#4, image-zoom→#3, auto-login→#5, order-sort→#6, terms→#7, complete-color→#4 |
| 0.89 | 6 | 0 | 12 / 18 | S1-4→#4, image-zoom→#3, auto-login→#5, order-sort→#6, terms→#7, complete-color→#4 |
| 0.90 | 7 | 0 | 11 / 18 | S1-4→#4, cart-total→#1, image-zoom→#3, auto-login→#5, order-sort→#6, terms→#7, complete-color→#4 |
