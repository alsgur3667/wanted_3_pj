// 원본 office.js(MIT, Copyright (c) 2026 cheoyu)를 참조해 새로 짰다. 라이선스 전문: assets/licenses/office_js_LICENSE.txt
import 'dart:math' as math;
import 'dart:ui';

import '../iso.dart';
import '../office_palette.dart';
import '../office_plan.dart';

const _rackTop = Color(0xFF3A3D44), _rackL = Color(0xFF24262B), _rackR = Color(0xFF1B1D21);
const _paper = Color(0xFFE8E8E8), _paperL = Color(0xFFC8C8C8), _paperR = Color(0xFFB3B3B3);
const _darkPlate = Color(0xFF3A3A3E);

/// 서버 랙 · 복사기 · 화분을 그린다. 그릴 종류가 아니면 false.
bool drawOfficeExtraProp(Canvas canvas, OfficeProp p, OfficePalette pal, {double t = 0}) {
  switch (p.kind) {
    case 'rack':
      _rack(canvas, p);
      return true;
    case 'printer':
      _printer(canvas, p, pal);
      return true;
    case 'plant':
      _plant(canvas, p, pal, t);
      return true;
    case 'cat':
      _cat(canvas, p);
      return true;
  }
  return false;
}

void _rack(Canvas c, OfficeProp p) {
  isoBox(c, p.x, p.y, 0, 0.7, 0.6, 1.9, top: _rackTop, left: _rackL, right: _rackR);
  final pts = rackLedPoints(p.x, p.y);
  for (var i = 0; i < pts.length; i++) {
    c.drawRect(Rect.fromCenter(center: pts[i], width: 2, height: 1.5),
        Paint()..color = rackLedColor(i));
  }
}

/// 서버 랙 앞면(isoBox 의 left 면) 평행사변형 네 꼭짓점.
List<Offset> rackFrontFace(double x, double y) {
  final yf = y + 0.6;
  return [iso(x, yf, 0), iso(x + 0.7, yf, 0), iso(x + 0.7, yf, 1.9), iso(x, yf, 1.9)];
}

/// 앞면 위 점등 자리. 줄 우선(index = r*cols + k).
List<Offset> rackLedPoints(double x, double y, {int cols = 4, int rows = 12}) => [
      for (var r = 0; r < rows; r++)
        for (var k = 0; k < cols; k++) iso(x + 0.12 + k * 0.14, y + 0.6, 1.75 - r * 0.13),
    ];

/// [i] 번 칸의 점등 색. 난수 없이 칸 번호로 정한다.
Color rackLedColor(int i) {
  if (i % 7 == 3) return officeRackLedAmber;
  if (i % 11 == 5) return officeRackLedGreen;
  return officeRackLedOff;
}

void _printer(Canvas c, OfficeProp p, OfficePalette pal) {
  isoBox(c, p.x, p.y, 0, 0.75, 0.55, 0.55,
      top: pal.deskTop, left: pal.deskL, right: pal.deskR);
  isoBox(c, p.x + 0.05, p.y + 0.05, 0.55, 0.65, 0.45, 0.28,
      top: _paper, left: _paperL, right: _paperR);
  isoBox(c, p.x + 0.15, p.y + 0.35, 0.83, 0.45, 0.15, 0.02,
      top: _paper, left: _paperL, right: _paperR);
  const z = 0.835;
  isoPoly(c, [
    iso(p.x + 0.1, p.y + 0.1, z),
    iso(p.x + 0.55, p.y + 0.1, z),
    iso(p.x + 0.55, p.y + 0.3, z),
    iso(p.x + 0.1, p.y + 0.3, z),
  ], _darkPlate);
}

/// 화분 잎 하나(돌린 타원). 화면 좌표.
class PlantLeaf {
  final Offset center;
  final double angle, w, h;

  /// 가운데 위쪽의 밝은 잎이면 true.
  final bool light;
  const PlantLeaf(this.center, this.angle, this.w, this.h, {this.light = false});

  Rect get bounds {
    final c = math.cos(angle), s = math.sin(angle);
    final hw = math.sqrt(math.pow(w / 2 * c, 2) + math.pow(h / 2 * s, 2));
    final hh = math.sqrt(math.pow(w / 2 * s, 2) + math.pow(h / 2 * c, 2));
    return Rect.fromCenter(center: center, width: hw * 2, height: hh * 2);
  }
}

/// 화분 도형 묶음. 화면 좌표(픽셀)이며 Canvas 와 무관하다.
class PlantShape {
  /// 화분 상자의 모서리 칸 좌표와 크기.
  final double x, y, z, r, potH;
  final List<PlantLeaf> leaves;

  /// 화분 상자의 세 면(왼쪽 · 오른쪽 · 위).
  final List<List<Offset>> potFaces;

  /// 상자와 모든 잎을 감싸는 사각형.
  final Rect bounds;
  const PlantShape(
      this.x, this.y, this.z, this.r, this.potH, this.leaves, this.potFaces, this.bounds);
}

PlantShape plantShape(OfficeProp p) {
  final onPanel = p.extra['onPanel'] == true;
  final z = (p.extra['z'] as num?)?.toDouble() ?? 0.0;
  final k = onPanel ? 0.5 : 1.0;
  final r = 0.18 * k;
  final ph = 0.3 * k;
  final x = p.x - r, y = p.y - r, w = r * 2, d = r * 2;
  final faces = [
    [iso(x, y + d, z), iso(x + w, y + d, z), iso(x + w, y + d, z + ph), iso(x, y + d, z + ph)],
    [iso(x + w, y, z), iso(x + w, y + d, z), iso(x + w, y + d, z + ph), iso(x + w, y, z + ph)],
    [iso(x, y, z + ph), iso(x + w, y, z + ph), iso(x + w, y + d, z + ph), iso(x, y + d, z + ph)],
  ];
  final b = iso(p.x, p.y, z + ph);
  final leaves = <PlantLeaf>[
    for (var i = 0; i < 6; i++)
      PlantLeaf(
          Offset(b.dx + math.cos(i / 6 * math.pi * 2) * 6 * k,
              b.dy - 13 * k + math.sin(i / 6 * math.pi * 2) * 3 * k),
          i / 6 * math.pi * 2 / 3,
          11 * k,
          26 * k),
    PlantLeaf(Offset(b.dx, b.dy - 20 * k), 0, 10 * k, 20 * k, light: true),
  ];
  Rect? bounds;
  for (final f in faces) {
    for (final q in f) {
      final rq = Rect.fromPoints(q, q);
      bounds = bounds == null ? rq : bounds.expandToInclude(rq);
    }
  }
  for (final l in leaves) {
    bounds = bounds!.expandToInclude(l.bounds);
  }
  return PlantShape(x, y, z, r, ph, leaves, faces, bounds!);
}

/// [t] 가 0 보다 크면 잎이 천천히 흔들린다(office.js:801, sin(t/1.4 + x) * 0.05 칸).
void _plant(Canvas c, OfficeProp p, OfficePalette pal, [double t = 0]) {
  final sway = t > 0 ? Offset(math.sin(t / 1.4 + p.x) * 0.05 * tileW, 0) : Offset.zero;
  final s = plantShape(p);
  isoBox(c, s.x, s.y, s.z, s.r * 2, s.r * 2, s.potH,
      top: shade(pal.pot, 10), left: pal.pot, right: shade(pal.pot, -15));
  for (final l in s.leaves) {
    _leaf(c, l.center + sway, l.angle, l.w, l.h, l.light ? shade(pal.plant, 22) : pal.plant);
  }
}

/// 고양이 도형 묶음. 화면 좌표(픽셀)이며 Canvas 와 무관하다.
class CatShape {
  final Rect shadow, body;
  final Offset headCenter;
  final double headR;
  final List<Path> ears;
  final Path tail;
  final Offset tailStart, tailTip;
  final double tailWidth;
  final Rect bounds;
  const CatShape({
    required this.shadow,
    required this.body,
    required this.headCenter,
    required this.headR,
    required this.ears,
    required this.tail,
    required this.tailStart,
    required this.tailTip,
    required this.tailWidth,
    required this.bounds,
  });
}

/// 몸을 낮추고 엎드린 고양이 도형. [foot] 은 발 위치, [s] 는 크기 배율.
CatShape catShape(Offset foot, double s) {
  final shadow = Rect.fromCenter(center: foot.translate(0, s), width: 22 * s, height: 5 * s);
  final body = Rect.fromCenter(center: foot.translate(1 * s, -4 * s), width: 16 * s, height: 8 * s);
  final headCenter = Offset(body.left + 1 * s, body.top + 2 * s);
  final headR = 4 * s;
  final ears = <Path>[
    for (final k in [-1.0, 1.0])
      Path()
        ..moveTo(headCenter.dx + k * 2.5 * s - 1.8 * s, headCenter.dy - headR * 0.8)
        ..lineTo(headCenter.dx + k * 2.5 * s, headCenter.dy - headR - 3 * s)
        ..lineTo(headCenter.dx + k * 2.5 * s + 1.8 * s, headCenter.dy - headR * 0.8)
        ..close(),
  ];
  final tailStart = Offset(body.right - 1 * s, body.center.dy + 1 * s);
  final tailTip = tailStart.translate(7 * s, -2.5 * s);
  final tail = Path()
    ..moveTo(tailStart.dx, tailStart.dy)
    ..cubicTo(tailStart.dx + 3 * s, tailStart.dy + 1.5 * s, tailStart.dx + 5 * s,
        tailStart.dy + 1 * s, tailTip.dx, tailTip.dy);
  const tailWidth = 2.5;
  var bounds = shadow.expandToInclude(body);
  bounds = bounds.expandToInclude(Rect.fromCircle(center: headCenter, radius: headR));
  for (final e in ears) {
    bounds = bounds.expandToInclude(e.getBounds());
  }
  bounds = bounds.expandToInclude(Rect.fromCenter(
      center: tailTip, width: tailWidth * s, height: tailWidth * s));
  return CatShape(
    shadow: shadow,
    body: body,
    headCenter: headCenter,
    headR: headR,
    ears: ears,
    tail: tail,
    tailStart: tailStart,
    tailTip: tailTip,
    tailWidth: tailWidth * s,
    bounds: bounds,
  );
}

/// 바닥에 엎드린 작은 주황 고양이: 그림자 · 옆으로 뻗은 꼬리 · 가로로 긴 몸 · 머리 · 세모 귀.
void _cat(Canvas c, OfficeProp p) {
  final k = catShape(iso(p.x, p.y, 0), 1);
  c.drawOval(k.shadow, Paint()..color = const Color(0x55000000));
  c.drawPath(
      k.tail,
      Paint()
        ..color = officeCatDark
        ..style = PaintingStyle.stroke
        ..strokeWidth = k.tailWidth
        ..strokeCap = StrokeCap.round);
  c.drawOval(k.body, Paint()..color = officeCat);
  c.drawOval(Rect.fromLTRB(k.body.left + 1, k.body.center.dy + 1, k.body.right - 1, k.body.bottom),
      Paint()..color = officeCatDark);
  c.drawCircle(k.headCenter, k.headR, Paint()..color = officeCat);
  for (final e in k.ears) {
    c.drawPath(e, Paint()..color = officeCatDark);
  }
}

void _leaf(Canvas c, Offset center, double angle, double w, double h, Color color) {
  c.save();
  c.translate(center.dx, center.dy);
  c.rotate(angle);
  c.drawOval(Rect.fromCenter(center: Offset.zero, width: w, height: h), Paint()..color = color);
  c.restore();
}
