// 원본 office.js(MIT, Copyright (c) 2026 cheoyu)를 참조해 새로 짰다. 라이선스 전문: assets/licenses/office_js_LICENSE.txt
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

/// 의자에 앉은 작은 픽셀 사람. [seat] 는 앉는 자리 바닥 칸 가운데.
/// side 'n' 은 책상 앞(남쪽)을 보고, 's' 는 책상(북쪽)을 보므로 뒤통수가 보인다.
void drawSeatedCharacter(Canvas canvas, Offset seat, int appearance, OfficePalette pal,
    {String side = 's'}) {
  final a = appearance < 0 ? -appearance : appearance;
  final skin = _skins[a % kBodyVariants];
  final hairStyle = (a ~/ 4) % kHairVariants;
  final hair = _hairs[hairStyle];
  final shirt = _shirts[(a ~/ 16) % kOutfitVariants];
  final b = iso(seat.dx, seat.dy, 0.34);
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
  // 팔 (타자) + 손
  final arm = shade(shirt, -18);
  r(-9, -20, 3, 8, arm);
  r(6, -20, 3, 8, arm);
  r(-9, -12, 3, 2, skin);
  r(6, -12, 3, 2, skin);
  // 머리
  r(-6, -36, 12, 12, skin);
  if (side == 'n') {
    r(-6, -36, 12, 4, hair);
    if (hairStyle == 1 || hairStyle == 2) {
      r(-7, -36, 2, 8, hair);
      r(5, -36, 2, 8, hair);
    }
    if (hairStyle == 2) r(-4, -38, 8, 2, hair);
    r(-4, -30, 2, 2, _eye);
    r(2, -30, 2, 2, _eye);
  } else {
    r(-6, -36, 12, 12, hair);
    if (hairStyle == 2) r(-4, -38, 8, 2, hair);
  }
}

/// 깊이 정렬에 들어가는 앉은 사람. 자기 의자보다 늦게 그려진다.
class SeatedCharacter implements Depthed {
  final OfficeDesk desk;
  final int appearance;
  const SeatedCharacter(this.desk, this.appearance);

  @override
  double get depth => desk.seat.dx + desk.seat.dy + 0.01;
}

/// 통로에 서 있는 사람. 앉은 사람과 같은 모양으로 그린다.
class StandingCharacter implements Depthed {
  final Offset spot;
  final int appearance;
  const StandingCharacter(this.spot, this.appearance);

  @override
  double get depth => spot.dx + spot.dy + 0.01;
}

/// 머리 꼭대기(−38) 바로 위, 이름표를 붙일 자리.
Offset nameTagAnchor(Offset seat) {
  final b = iso(seat.dx, seat.dy, 0.34);
  return Offset(b.dx.roundToDouble(), b.dy.roundToDouble() - 42);
}
