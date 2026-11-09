import 'dart:ui' show ImageFilter;

import 'package:flutter/material.dart';

import 'theme.dart';

/// 리퀴드 글라스(iyinchao/liquid-glass-studio)를 본뜬 상자.
/// 원본의 세 가지를 옮겼다: 반투명한 면, 가장자리 반사(얇은 빛 테두리),
/// 왼쪽 위와 오른쪽 아래로 모이는 빛 번짐. 바탕이 단색이라 굴절 대신 이 셋으로 유리를 보인다.

/// 앱의 둥근 상자는 모두 이것을 쓴다. tint를 주면 그 색이 비치는 유리(꼬리표 · 경고 상자),
/// rim을 주면 테두리를 그 색으로 강조한다(승인 대기 · 실패).
GlassDecoration glass(
  BuildContext context, {
  double radius = 14,
  Color? tint,
  Color? rim,
  double rimWidth = 1,
  bool shadow = true,
}) {
  final b = Theme.of(context).brightness;
  final dark = b == Brightness.dark;
  // 시연 패널처럼 앱 테마 밖에서 그려질 때도 쓸 수 있게 기본 색을 둔다
  final c = Theme.of(context).extension<AppColors>() ?? (dark ? AppColors.dark : AppColors.light);
  final base = c.card.withValues(alpha: dark ? 0.55 : 0.62);
  return GlassDecoration(
    brightness: b,
    radius: radius,
    fill: tint == null ? base : Color.alphaBlend(tint.withValues(alpha: dark ? 0.16 : 0.12), base),
    rim: rim ?? c.border,
    rimWidth: rimWidth,
    shadow: shadow && radius >= 10,
  );
}

class GlassDecoration extends Decoration {
  const GlassDecoration({
    required this.brightness,
    required this.radius,
    required this.fill,
    required this.rim,
    this.rimWidth = 1,
    this.shadow = true,
  });

  final Brightness brightness;
  final double radius;
  final Color fill, rim;
  final double rimWidth;
  final bool shadow;

  // 테두리는 상자 안쪽에 겹쳐 그린다. 여백을 두면 높이가 고정된 상자(바로가기 카드)가 넘친다
  @override
  EdgeInsetsGeometry get padding => EdgeInsets.zero;

  @override
  Path getClipPath(Rect rect, TextDirection textDirection) =>
      Path()..addRRect(RRect.fromRectAndRadius(rect, Radius.circular(radius)));

  @override
  bool hitTest(Size size, Offset position, {TextDirection? textDirection}) =>
      RRect.fromRectAndRadius(Offset.zero & size, Radius.circular(radius)).contains(position);

  @override
  BoxPainter createBoxPainter([VoidCallback? onChanged]) => _GlassPainter(this);

  @override
  bool operator ==(Object other) =>
      other is GlassDecoration &&
      other.brightness == brightness &&
      other.radius == radius &&
      other.fill == fill &&
      other.rim == rim &&
      other.rimWidth == rimWidth &&
      other.shadow == shadow;

  @override
  int get hashCode => Object.hash(brightness, radius, fill, rim, rimWidth, shadow);
}

class _GlassPainter extends BoxPainter {
  _GlassPainter(this.d);

  final GlassDecoration d;

  @override
  void paint(Canvas canvas, Offset offset, ImageConfiguration configuration) {
    final size = configuration.size;
    if (size == null) return;
    paintGlass(canvas, offset & size, d.radius,
        brightness: d.brightness, fill: d.fill, rim: d.rim, rimWidth: d.rimWidth, shadow: d.shadow);
  }
}

/// 유리 한 장을 그린다. 상자 꾸밈과 대화 상자 테두리가 함께 쓴다.
void paintGlass(
  Canvas canvas,
  Rect rect,
  double radius, {
  required Brightness brightness,
  required Color? fill,
  required Color rim,
  double rimWidth = 1,
  bool shadow = true,
}) {
  final dark = brightness == Brightness.dark;
  final rr = RRect.fromRectAndRadius(rect, Radius.circular(radius));
  final light = Colors.white.withValues(alpha: dark ? 0.42 : 0.95);

  if (shadow) {
    canvas.drawRRect(
      rr.shift(const Offset(0, 6)),
      Paint()
        ..color = Colors.black.withValues(alpha: dark ? 0.28 : 0.07)
        ..maskFilter = const MaskFilter.blur(BlurStyle.normal, 14),
    );
  }
  if (fill != null) canvas.drawRRect(rr, Paint()..color = fill);

  // 빛 번짐: 왼쪽 위에서 비스듬히 들어와 가운데에서 사라진다
  canvas.drawRRect(
    rr,
    Paint()
      ..shader = LinearGradient(
        begin: Alignment.topLeft,
        end: Alignment.bottomRight,
        colors: [Colors.white.withValues(alpha: dark ? 0.07 : 0.35), Colors.white.withValues(alpha: 0)],
        stops: const [0, 0.45],
      ).createShader(rect),
  );

  // 가장자리 반사: 왼쪽 위가 가장 밝고, 반대편 오른쪽 아래에도 약하게 맺힌다
  final edge = rr.deflate(rimWidth / 2);
  canvas.drawRRect(
    edge,
    Paint()
      ..style = PaintingStyle.stroke
      ..strokeWidth = rimWidth
      ..shader = LinearGradient(
        begin: Alignment.topLeft,
        end: Alignment.bottomRight,
        colors: [Color.alphaBlend(light, rim), rim, rim, Color.alphaBlend(light.withValues(alpha: light.a * 0.5), rim)],
        stops: const [0, 0.35, 0.7, 1],
      ).createShader(rect),
  );
  // 두께감: 테두리 바로 안쪽의 아주 옅은 두 번째 선
  if (rect.shortestSide > 28) {
    canvas.drawRRect(
      edge.deflate(rimWidth + 0.5),
      Paint()
        ..style = PaintingStyle.stroke
        ..strokeWidth = 1
        ..color = Colors.white.withValues(alpha: dark ? 0.05 : 0.5),
    );
  }
}

/// 다른 내용 위에 떠 있는 유리(입력창). 뒤에 지나가는 내용을 흐려 비친다.
class FloatingGlass extends StatelessWidget {
  const FloatingGlass({super.key, required this.child, this.radius = 18, this.padding, this.tint});

  final Widget child;
  final double radius;
  final EdgeInsetsGeometry? padding;
  final Color? tint;

  @override
  Widget build(BuildContext context) {
    return DecoratedBox(
      decoration: glass(context, radius: radius, tint: tint).withoutFill(),
      child: ClipRRect(
        borderRadius: BorderRadius.circular(radius),
        child: BackdropFilter(
          filter: ImageFilter.blur(sigmaX: 18, sigmaY: 18),
          child: Container(padding: padding, decoration: glass(context, radius: radius, tint: tint, shadow: false), child: child),
        ),
      ),
    );
  }
}

extension on GlassDecoration {
  /// 그림자만 남긴 것. 흐림은 잘린 안쪽에서 하고, 그림자는 바깥에 그려야 해서 둘로 나눈다
  GlassDecoration withoutFill() => GlassDecoration(
      brightness: brightness, radius: radius, fill: Colors.transparent, rim: Colors.transparent, rimWidth: 0, shadow: shadow);
}

/// 대화 상자 · 메뉴용 유리 테두리. 테마에 넣어 모든 AlertDialog · Dialog · 메뉴가 같은 유리를 쓴다.
class GlassBorder extends RoundedRectangleBorder {
  const GlassBorder({required this.brightness, required this.rim, this.radius = 18})
      : super(borderRadius: const BorderRadius.all(Radius.circular(18)));

  final Brightness brightness;
  final Color rim;
  final double radius;

  @override
  BorderRadiusGeometry get borderRadius => BorderRadius.circular(radius);

  @override
  void paint(Canvas canvas, Rect rect, {TextDirection? textDirection}) {
    paintGlass(canvas, rect, radius, brightness: brightness, fill: null, rim: rim, shadow: false);
  }

  @override
  GlassBorder copyWith({BorderSide? side, BorderRadiusGeometry? borderRadius}) => this;

  @override
  GlassBorder scale(double t) => this;
}
