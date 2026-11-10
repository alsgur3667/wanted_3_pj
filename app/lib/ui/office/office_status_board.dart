import 'package:flutter/material.dart';

import '../../state/office_controller.dart';
import '../../state/office_model.dart';
import '../theme.dart';
import 'name_tag_painter.dart' show actorName;

const _orange = Color(0xFFF59E0B);

/// 배치 A 오른쪽 «상황판»: 막힌 이슈 · 진행 막대 · 역할별 지금 하는 일.
class OfficeStatusBoard extends StatelessWidget {
  const OfficeStatusBoard({super.key, required this.ctrl});

  final OfficeController ctrl;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final counts = ctrl.counts;
    final blocked = ctrl.blockedIssues;
    final factor = counts.total == 0
        ? 0.0
        : (counts.done / counts.total).clamp(0.0, 1.0);
    Widget sub(String t) => Padding(
          padding: const EdgeInsets.only(top: 16, bottom: 8),
          child: Text(t,
              style: TextStyle(
                  fontSize: 12, fontWeight: FontWeight.w700, color: c.muted)),
        );
    return SingleChildScrollView(
      child: SizedBox(
        width: double.infinity,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text('상황판',
                style: TextStyle(
                    fontSize: 14, fontWeight: FontWeight.w700, color: c.muted)),
            sub('막힌 이슈'),
            if (blocked.isEmpty)
              Text('막힌 이슈가 없습니다',
                  style: TextStyle(fontSize: 13, color: c.muted))
            else
              for (final b in blocked)
                InkWell(
                  key: Key('office-blocked-${b.number}'),
                  onTap: () => b.job != null
                      ? ctrl.select(b.job)
                      : ctrl.selectKey(b.sessionKey),
                  child: Padding(
                    padding: const EdgeInsets.symmetric(vertical: 4),
                    child: Row(
                      children: [
                        Container(
                          width: 18,
                          height: 18,
                          alignment: Alignment.center,
                          decoration: const BoxDecoration(
                              color: _orange, shape: BoxShape.circle),
                          child: const Text('!',
                              style: TextStyle(
                                  fontSize: 12,
                                  fontWeight: FontWeight.w800,
                                  color: Colors.black)),
                        ),
                        const SizedBox(width: 8),
                        Expanded(
                          child: Text(
                            '${b.number == null ? '' : '#${b.number} '}${b.title}'
                                .trim(),
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: const TextStyle(fontSize: 13),
                          ),
                        ),
                      ],
                    ),
                  ),
                ),
            sub('진행'),
            Text('${counts.done}/${counts.total}',
                style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w700)),
            const SizedBox(height: 6),
            Container(
              key: const Key('office-progress-bar'),
              // 유리 예외(glass_test 의 allowed): 진행 막대는 바탕과 채운 칸의 색 차이가 곧 진행 정도라 유리로 흐리면 값이 흐려진다
              width: double.infinity,
              height: 8,
              decoration: BoxDecoration(
                color: c.border,
                borderRadius: BorderRadius.circular(4),
              ),
              child: ClipRRect(
                borderRadius: BorderRadius.circular(4),
                child: FractionallySizedBox(
                  alignment: Alignment.centerLeft,
                  widthFactor: factor,
                  child: Container(color: c.accent),
                ),
              ),
            ),
            const SizedBox(height: 6),
            Text('진행 중 ${counts.running} · 확인 대기 ${counts.waiting}',
                style: TextStyle(fontSize: 12, color: c.muted)),
            sub('역할별 지금 하는 일'),
            for (final r in OfficeRole.values)
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 3),
                child: Row(
                  key: Key('office-role-${r.name}'),
                  children: [
                    SizedBox(
                      width: 104,
                      child: Text(actorName(r, ctrl.roleLead[r]),
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(
                              fontSize: 12,
                              fontWeight: FontWeight.w600,
                              color: c.muted)),
                    ),
                    Expanded(
                      child: Text(ctrl.roleActivity[r] ?? idleText,
                          key: Key('office-board-value-${r.name}'),
                          softWrap: false,
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: const TextStyle(fontSize: 12)),
                    ),
                  ],
                ),
              ),
          ],
        ),
      ),
    );
  }
}
