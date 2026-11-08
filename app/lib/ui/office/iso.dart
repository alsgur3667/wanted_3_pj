// 원본 office.js(MIT, Copyright (c) 2026 cheoyu)를 참조해 새로 짰다. 라이선스 전문: assets/licenses/office_js_LICENSE.txt
import 'dart:math' as math;
import 'dart:typed_data';
import 'dart:ui';

/// 아이소메트릭 좌표 도구. 타일 64×32, 높이 1칸 = 32px.
const double tileW = 64;
const double tileH = 32;
const double wallH = 2.4;

/// 바닥 칸 (x, y, z) 를 화면 좌표로 바꾼다.
Offset iso(double x, double y, [double z = 0]) =>
    Offset((x - y) * tileW / 2, (x + y) * tileH / 2 - z * tileH);

void isoPoly(Canvas canvas, List<Offset> pts, Color? fill, {Color? stroke}) {
  final path = Path()..addPolygon(pts, true);
  if (fill != null) {
    canvas.drawPath(path, Paint()..color = fill..style = PaintingStyle.fill);
  }
  if (stroke != null) {
    canvas.drawPath(
        path,
        Paint()
          ..color = stroke
          ..style = PaintingStyle.stroke
          ..strokeWidth = 1);
  }
}

/// 윗면 · 왼쪽면(앞, y+d) · 오른쪽면(x+w) 이 있는 입체 상자.
void isoBox(Canvas canvas, double x, double y, double z, double w, double d,
    double h,
    {required Color top, required Color left, required Color right}) {
  isoPoly(canvas,
      [iso(x, y + d, z), iso(x + w, y + d, z), iso(x + w, y + d, z + h), iso(x, y + d, z + h)], left);
  isoPoly(canvas,
      [iso(x + w, y, z), iso(x + w, y + d, z), iso(x + w, y + d, z + h), iso(x + w, y, z + h)], right);
  isoPoly(canvas,
      [iso(x, y, z + h), iso(x + w, y, z + h), iso(x + w, y + d, z + h), iso(x, y + d, z + h)], top);
}

/// 바닥 반지름 [r] 칸이 화면에서 갖는 가로 반지름(px).
double isoFloorRx(double r, {double tw = tileW}) => r * tw / math.sqrt2;

/// 바닥 반지름 [r] 칸이 화면에서 갖는 세로 반지름(px).
double isoFloorRy(double r, {double th = tileH}) => r * th / math.sqrt2;

/// 높이 [z] 에 깔린 바닥 타원. 반지름 [rx] · [ry] 는 칸 단위.
void isoFloorEllipse(Canvas canvas, double cx, double cy, double rx, double ry,
    double z, Color color,
    {double tw = tileW, double th = tileH}) {
  final o = iso(cx, cy, z);
  // 옛 그림과 같은 화소가 나오도록 경로로 칠한다.
  canvas.drawPath(
      Path()
        ..addOval(Rect.fromCenter(
            center: o,
            width: 2 * isoFloorRx(rx, tw: tw),
            height: 2 * isoFloorRy(ry, th: th))),
      Paint()..color = color);
}

/// y 가 고정인 세로 면.
void isoQuadY(Canvas canvas, double y, double x0, double x1, double z0,
    double z1, Color color) {
  isoPoly(canvas,
      [iso(x0, y, z0), iso(x1, y, z0), iso(x1, y, z1), iso(x0, y, z1)], color);
}

/// x 가 고정인 세로 면.
void isoQuadX(Canvas canvas, double x, double y0, double y1, double z0,
    double z1, Color color) {
  isoPoly(canvas,
      [iso(x, y0, z0), iso(x, y1, z0), iso(x, y1, z1), iso(x, y0, z1)], color);
}

/// 화면 좌표 두 점을 잇는 선.
void isoLine(Canvas canvas, Offset a, Offset b, Color color,
    [double width = 1]) {
  canvas.drawLine(a, b, Paint()..color = color..strokeWidth = width);
}

/// RGB 에 [amt] 를 더하고 0–255 로 자른다.
Color shade(Color c, int amt) {
  int f(double v) => ((v * 255).round() + amt).clamp(0, 255);
  return Color.fromARGB((c.a * 255).round(), f(c.r), f(c.g), f(c.b));
}

enum WallSide { y0, x0 }

/// 벽 위의 평평한 그림을 그린다. y0 벽은 +0.5, x0 벽은 -0.5 기울임.
void onWall(Canvas canvas, WallSide side, double a, double z,
    void Function(Canvas) fn) {
  final o = side == WallSide.y0 ? iso(a, 0, z) : iso(0, a, z);
  canvas.save();
  canvas.translate(o.dx, o.dy);
  canvas.transform(Float64List.fromList([
    1, side == WallSide.y0 ? 0.5 : -0.5, 0, 0, //
    0, 1, 0, 0,
    0, 0, 1, 0,
    0, 0, 0, 1,
  ]));
  fn(canvas);
  canvas.restore();
}

/// 벽 한 칸(가로 1칸 · 높이 1칸)을 화면으로 옮기는 4×4 행렬(열 우선).
/// 열 0 = 벽 가로축, 열 1 = 높이축(아래 +).
Float64List wallMatrix(WallSide side) {
  final u = side == WallSide.y0 ? iso(1, 0) - iso(0, 0) : iso(0, 0) - iso(0, 1);
  return Float64List.fromList([
    u.dx, u.dy, 0, 0, //
    0, tileH, 0, 0,
    0, 0, 1, 0,
    0, 0, 0, 1,
  ]);
}

/// 벽 위 그림을 칸 단위로 그린다. 원은 벽 기울기대로 찌그러진다.
void onWallUnits(Canvas canvas, WallSide side, double a, double z,
    void Function(Canvas) fn) {
  final o = side == WallSide.y0 ? iso(a, 0, z) : iso(0, a, z);
  canvas.save();
  canvas.translate(o.dx, o.dy);
  canvas.transform(wallMatrix(side));
  fn(canvas);
  canvas.restore();
}

/// 깊이 정렬용 그릴 거리. depth(x+y) 가 작은 것부터 그린다.
/// depth 로 정렬할 수 있는 것.
abstract interface class Depthed {
  double get depth;
}

class IsoDrawable implements Depthed {
  @override
  final double depth;
  final void Function(Canvas) draw;
  const IsoDrawable(this.depth, this.draw);

  factory IsoDrawable.box(double x, double y, double w, double d,
          void Function(Canvas) draw) =>
      IsoDrawable((x + w / 2) + (y + d / 2), draw);
}

/// depth 오름차순, 같으면 넣은 순서 유지.
List<T> depthSorted<T extends Depthed>(List<T> items) {
  final idx = List<int>.generate(items.length, (i) => i);
  idx.sort((a, b) {
    final c = items[a].depth.compareTo(items[b].depth);
    return c != 0 ? c : a.compareTo(b);
  });
  return [for (final i in idx) items[i]];
}
