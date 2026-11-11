// 원본 office.js(MIT, Copyright (c) 2026 cheoyu)를 참조해 새로 짰다. 라이선스 전문: assets/licenses/office_js_LICENSE.txt
import 'dart:math' as math;
import 'dart:ui';

import 'package:agent_desktop/state/office_model.dart';

import 'iso.dart';
import 'office_palette.dart';
import 'office_plan.dart';

const _skins = [Color(0xFFF3CFB0), Color(0xFFE5B38F), Color(0xFFC98D66), Color(0xFF9A6646)];
const _hairs = [Color(0xFF2A2019), Color(0xFF4B3020), Color(0xFF8A4B2A), Color(0xFFC99A5B)];
const _shirts = [
  Color(0xFFC96442), Color(0xFFD9825F), Color(0xFFB4553A), // claude
  Color(0xFF10A37F), Color(0xFF2BB38F), Color(0xFF0D8A6B), // codex
];
const _pants = Color(0xFF3A4150);
const _eye = Color(0xFF1A1A1A);

/// 사람마다 다른 동작 박자(0 ~ 2π). 원본 office.js:532 의 phase 와 같은 식이고, 키에서 늘 같은 값이 나온다(11/11)
double phaseOf(String key) {
  var h = 0x811c9dc5;
  for (final u in key.codeUnits) {
    h = ((h ^ u) * 0x01000193) & 0xffffffff;
  }
  return (h % 1000) / 1000 * 2 * math.pi;
}

/// 시각 0 이면 모든 움직임이 0 이다. 그래서 멈춘 그림(시험 · 움직임 줄이기)은 11/09 그림과 같다
bool _on(double t, double phase, double speed, double above) => t > 0 && math.sin(t * speed + phase) > above;

int _sway(double t, double phase, double speed, double amp) => t > 0 ? (math.sin(t * speed + phase) * amp).round() : 0;

(Color, int, Color, Color) _look(int appearance) {
  final a = appearance < 0 ? -appearance : appearance;
  final hairStyle = (a ~/ 4) % kHairVariants;
  return (_skins[a % kBodyVariants], hairStyle, _hairs[hairStyle], _shirts[(a ~/ 16) % kOutfitVariants]);
}

/// 의자에 앉은 작은 픽셀 사람. [seat] 는 앉는 자리 바닥 칸 가운데.
/// side 'n' 은 책상 앞(남쪽)을 보고, 's' 는 책상(북쪽)을 보므로 뒤통수가 보인다.
void drawSeatedCharacter(Canvas canvas, Offset seat, int appearance, OfficePalette pal,
    {String side = 's', SeatStatus? status, double t = 0, double phase = 0, bool nap = false, bool smile = false}) {
  final (skin, hairStyle, hair, shirt) = _look(appearance);
  final b = iso(seat.dx, seat.dy, 0.34);
  final ho = nap ? 4.0 : 0.0; // 낮잠이면 고개를 떨군다(원본 office.js:1273)
  final floor = iso(seat.dx, seat.dy);
  final cx = b.dx.roundToDouble();
  final by = b.dy.roundToDouble();

  void r(double x, double y, double w, double h, Color c) =>
      canvas.drawRect(Rect.fromLTWH(cx + x, by + y, w, h), Paint()..color = c);

  canvas.drawRect(
      Rect.fromLTWH(cx - 8, floor.dy.roundToDouble() - 2, 16, 4), Paint()..color = pal.shadow);
  // 바지
  r(-7, -8, 6, 8, _pants);
  r(1, -8, 6, 8, _pants);
  // 몸통 + 목
  r(-7, -22, 14, 14, shirt);
  r(-2, -24, 4, 2, skin);
  // 팔 (타자) + 손. 일하는 중이면 두 손이 번갈아 올라간다(원본 office.js:1210-1214, sin(t*18+phase))
  final arm = shade(shirt, -18);
  final typing = t > 0 && (status == null || status == SeatStatus.working);
  final k1 = typing && _on(t, phase, 18, 0) ? 1.0 : 0.0;
  final k2 = typing ? 1 - k1 : 0.0;
  r(-9, -20 - k1, 3, 8, arm);
  r(-9, -12 - k1, 3, 2, skin);
  if (status == SeatStatus.blocked) {
    // 든 손을 흔든다(원본 wave, sin(t*8+phase))
    final w = _sway(t, phase, 8, 1.5).toDouble();
    r(6, -40, 3, 18, arm);
    r(6 + w, -42, 3, 2, skin);
  } else {
    r(6, -20 - k2, 3, 8, arm);
    r(6, -12 - k2, 3, 2, skin);
  }
  // 머리
  r(-6, -36 + ho, 12, 12, skin);
  if (side == 'n') {
    r(-6, -36 + ho, 12, 4, hair);
    if (hairStyle == 1 || hairStyle == 2) {
      r(-7, -36 + ho, 2, 8, hair);
      r(5, -36 + ho, 2, 8, hair);
    }
    if (hairStyle == 2) r(-4, -38 + ho, 8, 2, hair);
    final eye = nap || _on(t, phase * 3, 0.7, 0.985) ? 1.0 : 2.0; // 가끔 깜빡임(원본 office.js:1284), 낮잠이면 감음
    r(-4, -30 + ho, 2, eye, _eye);
    r(2, -30 + ho, 2, eye, _eye);
    if (smile && !nap) r(-2, -27 + ho, 4, 1, _eye); // 쉬는 사람은 웃는다(office.js:1288)
  } else {
    r(-6, -36 + ho, 12, 12, hair);
    if (hairStyle == 2) r(-4, -38 + ho, 8, 2, hair);
  }
}

/// 통로에 선 사람. [spot] 은 서 있는 바닥 칸 가운데이고 발끝이 그 점에 닿는다.
/// 머리 크기는 앉은 사람과 같고(12px), 다리 길이만큼 키가 크다. 의자는 그리지 않는다.
void paintStandingCharacter(Canvas canvas, Offset spot, int appearance, OfficePalette pal,
    {String side = 'n', SeatStatus? status, double t = 0, double phase = 0, bool walk = false, bool smile = false}) {
  final (skin, hairStyle, hair, shirt) = _look(appearance);
  final f = iso(spot.dx, spot.dy);
  // 걸을 때 두 다리가 번갈아 들린다(원본 office.js:1166-1196)
  final lift = walk && t > 0 ? (math.sin(t * 12 + phase) * 2).roundToDouble() : 0.0;
  final cx = f.dx.roundToDouble();
  final fy = f.dy.roundToDouble();

  void r(double x, double y, double w, double h, Color c) =>
      canvas.drawRect(Rect.fromLTWH(cx + x, fy + y, w, h), Paint()..color = c);

  canvas.drawOval(
      Rect.fromCenter(center: Offset(cx, fy), width: 16, height: 6), Paint()..color = pal.shadow);
  // 머리 -> 윗옷 -> 두 다리 -> 발
  r(-6, -46, 12, 12, skin);
  if (side == 'n') {
    r(-6, -46, 12, 4, hair);
    if (hairStyle == 1 || hairStyle == 2) {
      r(-7, -46, 2, 8, hair);
      r(5, -46, 2, 8, hair);
    }
    if (hairStyle == 2) r(-4, -48, 8, 2, hair);
    final eye = _on(t, phase * 3, 0.7, 0.985) ? 1.0 : 2.0;
    r(-4, -40, 2, eye, _eye);
    r(2, -40, 2, eye, _eye);
    if (smile) r(-2, -37, 4, 1, _eye);
  } else {
    r(-6, -46, 12, 12, hair);
    if (hairStyle == 2) r(-4, -48, 8, 2, hair);
  }
  r(-2, -34, 4, 2, skin);
  r(-7, -32, 14, 14, shirt);
  final arm = shade(shirt, -18);
  r(-9, -31, 3, 10, arm);
  r(-9, -21, 3, 2, skin);
  if (status == SeatStatus.blocked) {
    final w = _sway(t, phase, 8, 1.5).toDouble();
    r(6, -50, 3, 19, arm);
    r(6 + w, -52, 3, 2, skin);
  } else {
    r(6, -31, 3, 10, arm);
    r(6, -21, 3, 2, skin);
  }
  r(-6, -18 - lift, 5, 14, _pants);
  r(1, -18 + lift, 5, 14, _pants);
  final shoe = shade(_pants, -20);
  r(-7, -4 - lift, 6, 4, shoe);
  r(1, -4 + lift, 6, 4, shoe);
}

/// 깊이 정렬에 들어가는 앉은 사람. 자기 의자보다 늦게 그려진다.
class SeatedCharacter implements Depthed {
  final OfficeDesk desk;
  final int appearance;
  final SeatStatus? status;
  final double phase;
  const SeatedCharacter(this.desk, this.appearance, {this.status, this.phase = 0});

  @override
  double get depth => desk.seat.dx + desk.seat.dy + 0.01;
}

/// 통로에 서 있는 사람. 선 자세로 따로 그린다(깊이는 발 위치 기준).
class StandingCharacter implements Depthed {
  final Offset spot;
  final int appearance;
  final SeatStatus? status;
  final double phase;
  const StandingCharacter(this.spot, this.appearance, {this.status, this.phase = 0});

  @override
  double get depth => spot.dx + spot.dy + 0.01;
}

/// 머리 꼭대기(−38) 바로 위, 이름표를 붙일 자리.
Offset nameTagAnchor(Offset seat) {
  final b = iso(seat.dx, seat.dy, 0.34);
  return Offset(b.dx.roundToDouble(), b.dy.roundToDouble() - 42);
}

/// 앉은 사람의 머리 · 몸을 합친 사각형.
Rect seatedCharacterRect(Offset seat) {
  final b = iso(seat.dx, seat.dy, 0.34);
  final cx = b.dx.roundToDouble(), by = b.dy.roundToDouble();
  return Rect.fromLTRB(cx - 9, by - 38, cx + 9, by);
}

/// 선 사람의 머리 · 몸을 합친 사각형(발이 아래 끝).
Rect standingCharacterRect(Offset spot) {
  return standBodyRect(spot);
}
