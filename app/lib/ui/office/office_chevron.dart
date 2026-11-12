import 'package:flutter/material.dart';

/// 그린 꺾쇠. up 이면 위로 뒤집는다.
class OfficeChevron extends StatelessWidget {
  const OfficeChevron({
    super.key,
    required this.color,
    this.up = false,
    this.size = 12,
  });

  final Color color;
  final bool up;
  final double size;

  @override
  Widget build(BuildContext context) => Transform.flip(
    flipY: up,
    child: CustomPaint(
      size: Size(size, size),
      painter: _OfficeChevronPainter(color),
    ),
  );
}

class _OfficeChevronPainter extends CustomPainter {
  _OfficeChevronPainter(this.color);

  final Color color;

  @override
  void paint(Canvas canvas, Size size) {
    final p = Paint()
      ..color = color
      ..strokeWidth = 1.6
      ..strokeCap = StrokeCap.round
      ..style = PaintingStyle.stroke;
    canvas.drawLine(Offset(2, size.height * 0.35), Offset(size.width / 2, size.height * 0.7), p);
    canvas.drawLine(Offset(size.width / 2, size.height * 0.7), Offset(size.width - 2, size.height * 0.35), p);
  }

  @override
  bool shouldRepaint(_OfficeChevronPainter old) => old.color != color;
}
