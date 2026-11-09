import 'package:flutter/material.dart';

import '../../state/office_controller.dart';
import '../theme.dart';
import 'office_text.dart' show officeKickerStyle;

/// 사무실 맨 위 머리줄: 제목 · 호스트 연결 알약 · 대시보드 링크.
class OfficeHeaderBar extends StatelessWidget {
  const OfficeHeaderBar({super.key, required this.ctrl, this.onOpenDashboard});

  final OfficeController ctrl;
  final VoidCallback? onOpenDashboard;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    return Container(
      key: const Key('office-header'),
      padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 14),
      decoration: BoxDecoration(
        border: Border(bottom: BorderSide(color: c.border)),
      ),
      child: Row(
        children: [
          Text(
            '에이전트 사무실',
            style: TextStyle(
              fontSize: 18,
              fontWeight: FontWeight.w800,
              color: c.text,
            ),
          ),
          const SizedBox(width: 12),
          Container(width: 1, height: 16, color: c.border),
          const SizedBox(width: 12),
          Text('프로젝트 관측', style: officeKickerStyle(c.muted)),
          const Spacer(),
          ListenableBuilder(
            listenable: ctrl.auto,
            builder: (context, _) {
              final st = ctrl.hostConnected;
              final color = switch (st) {
                OfficeHostState.connected => const Color(0xFF4CAF7A),
                OfficeHostState.disconnected => c.danger,
                OfficeHostState.checking => c.muted,
              };
              return Container(
                key: const Key('office-host-pill'),
                padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 5),
                decoration: BoxDecoration(
                  borderRadius: BorderRadius.circular(999),
                  border: Border.all(color: c.border),
                ),
                child: Row(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Text('●', style: TextStyle(fontSize: 10, color: color)),
                    const SizedBox(width: 6),
                    Text(
                      switch (st) {
                        OfficeHostState.connected => '호스트 연결됨',
                        OfficeHostState.disconnected => '호스트 연결 끊김',
                        OfficeHostState.checking => '호스트 연결 확인 중',
                      },
                      style: TextStyle(fontSize: 12, color: c.text),
                    ),
                  ],
                ),
              );
            },
          ),
          const SizedBox(width: 16),
          InkWell(
            key: const Key('office-dashboard-link'),
            onTap: onOpenDashboard,
            child: Text(
              '자동화 대시보드 ↗',
              style: TextStyle(fontSize: 13, color: c.accent),
            ),
          ),
        ],
      ),
    );
  }
}

/// 머리줄 아래 선택줄: «배치» 라벨 + 선택 상자. 오른쪽 끝은 단추 자리.
class OfficeSelectBar extends StatelessWidget {
  const OfficeSelectBar({super.key, required this.ctrl});

  final OfficeController ctrl;

  static const _names = {
    'a': 'A: 사무실 + 오른쪽 상황판',
    'b': 'B: 위 숫자 카드 + 사무실 + 아래 상세',
  };

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final cur = ctrl.layout == 'b' ? 'b' : 'a';
    return Container(
      key: const Key('office-select-bar'),
      padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 8),
      decoration: BoxDecoration(
        border: Border(
          bottom: BorderSide(color: c.border),
        ),
      ),
      child: Row(
        children: [
          Text('배치', style: TextStyle(fontSize: 12, color: c.muted)),
          const SizedBox(width: 10),
          PopupMenuButton<String>(
            key: const Key('office-layout-select'),
            tooltip: '',
            color: c.card,
            padding: EdgeInsets.zero,
            onSelected: ctrl.setLayout,
            itemBuilder: (_) => [
              for (final e in _names.entries)
                PopupMenuItem<String>(
                  value: e.key,
                  child: Text(
                    e.value,
                    style: TextStyle(fontSize: 13, color: c.text),
                  ),
                ),
            ],
            child: Container(
              padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
              decoration: BoxDecoration(
                borderRadius: BorderRadius.circular(6),
                border: Border.all(color: c.border),
              ),
              child: Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Text(
                    _names[cur]!,
                    style: TextStyle(fontSize: 13, color: c.text),
                  ),
                  const SizedBox(width: 8),
                  CustomPaint(
                    size: const Size(12, 12),
                    painter: _ChevronPainter(c.muted),
                  ),
                ],
              ),
            ),
          ),
          const Spacer(),
          const SizedBox(key: Key('office-select-bar-slot')),
        ],
      ),
    );
  }
}

class _ChevronPainter extends CustomPainter {
  _ChevronPainter(this.color);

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
  bool shouldRepaint(_ChevronPainter old) => old.color != color;
}
