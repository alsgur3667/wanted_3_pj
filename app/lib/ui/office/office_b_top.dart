import 'package:flutter/material.dart';

import '../../state/office_controller.dart';
import '../theme.dart';
import 'office_text.dart' show officeKickerStyle;

/// 배치 B 위쪽: 왼쪽에 머리글 · 제목 · 설명, 오른쪽에 탭 세 개.
class OfficeBTitle extends StatelessWidget {
  const OfficeBTitle({super.key, required this.ctrl});

  final OfficeController ctrl;

  static const _tabs = [
    (OfficeChipFilter.all, '전체', 'office-b-tab-all'),
    (OfficeChipFilter.seated, '실행 세션', 'office-b-tab-seated'),
    (OfficeChipFilter.linked, '연결 이슈', 'office-b-tab-linked'),
  ];

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    return Row(
      key: const Key('office-b-title'),
      crossAxisAlignment: CrossAxisAlignment.end,
      children: [
        Expanded(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text('작업 공간 / 관측한 세션', style: officeKickerStyle(c.muted)),
              const SizedBox(height: 4),
              Text(
                ctrl.directionTitle ?? '자동화 사무실',
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: TextStyle(
                  fontSize: 26,
                  fontWeight: FontWeight.w800,
                  color: c.text,
                ),
              ),
              const SizedBox(height: 4),
              Text(
                '지금 실행의 세션과 이슈 상태를 보여 줍니다',
                style: TextStyle(fontSize: 13, color: c.muted),
              ),
            ],
          ),
        ),
        for (final t in _tabs)
          GestureDetector(
            key: Key(t.$3),
            behavior: HitTestBehavior.opaque,
            onTap: () => ctrl.setChipFilter(t.$1),
            child: Container(
              margin: const EdgeInsets.only(left: 4),
              padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 7),
              decoration: BoxDecoration(
                color: ctrl.chipFilter == t.$1 ? c.card : null,
                borderRadius: BorderRadius.circular(999),
              ),
              child: Text(
                t.$2,
                style: TextStyle(
                  fontSize: 13,
                  fontWeight: FontWeight.w600,
                  color: ctrl.chipFilter == t.$1 ? c.text : c.muted,
                ),
              ),
            ),
          ),
      ],
    );
  }
}

/// 배치 B 숫자 카드: 한 줄 테두리 상자를 [columns] 칸씩 나눈다(4 또는 2).
class OfficeStatCards extends StatelessWidget {
  const OfficeStatCards({super.key, required this.ctrl, this.columns = 4});

  final OfficeController ctrl;
  final int columns;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final n = ctrl.counts;
    final cells = [
      ('진행 중', '${n.running}'),
      ('막힘', '${n.blocked}'),
      ('확인 대기', '${n.waiting}'),
      ('끝남 / 전체', '${n.done} / ${n.total}'),
    ];
    Widget cell(int i) => Expanded(
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(cells[i].$1, style: TextStyle(fontSize: 12, color: c.muted)),
            const SizedBox(height: 4),
            Text(
              cells[i].$2,
              style: TextStyle(
                fontSize: 24,
                fontWeight: FontWeight.w800,
                color: c.text,
              ),
            ),
          ],
        ),
      ),
    );
    Widget line(List<int> idx) => IntrinsicHeight(
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          for (var k = 0; k < idx.length; k++) ...[
            if (k > 0) VerticalDivider(width: 1, thickness: 1, color: c.border),
            cell(idx[k]),
          ],
        ],
      ),
    );
    return Container(
      key: const Key('office-stat-cards'),
      decoration: BoxDecoration(
        color: c.sidebar,
        borderRadius: BorderRadius.circular(10),
        border: Border.all(color: c.border),
      ),
      child: columns == 2
          ? Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                line(const [0, 1]),
                Divider(height: 1, thickness: 1, color: c.border),
                line(const [2, 3]),
              ],
            )
          : line(const [0, 1, 2, 3]),
    );
  }
}
