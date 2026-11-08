import 'package:flutter/material.dart';

import '../../state/office_model.dart';

const String _unknown = '미확인';

/// 사무실 장면 안 오른쪽에 겹치는 «선택한 작업자» 카드. 모든 글자는 한국어다.
class OfficeActorCard extends StatelessWidget {
  const OfficeActorCard({
    super.key,
    required this.seat,
    required this.role,
    required this.onClose,
    this.onOpenHistory,
  });

  final Seat seat;
  final OfficeRole role;
  final VoidCallback onClose;

  /// 기록 화면으로 가는 콜백. 이슈 번호 · 작업이 없으면 단추가 꺼진다.
  final void Function(int number, String job, String title)? onOpenHistory;

  static const _blue = Color(0xFF3B8EE0);
  static const _muted = Color(0xFF9AA3B5);

  @override
  Widget build(BuildContext context) {
    final number = seat.number;
    final job = seat.job;
    final name = role == OfficeRole.chief
        ? '${role.label} 방향'
        : '${role.label} #${number ?? _unknown}';
    final now = seat.now.isEmpty ? _unknown : seat.now;
    final title = seat.title.isEmpty ? _unknown : seat.title;
    final canOpen = number != null && job != null && onOpenHistory != null;
    return Container(
      key: const Key('office-actor-card'),
      width: 290,
      constraints: const BoxConstraints(maxWidth: 290),
      padding: const EdgeInsets.fromLTRB(18, 14, 18, 18),
      decoration: BoxDecoration(
        color: const Color(0xF61A1C24),
        borderRadius: BorderRadius.circular(14),
        border: Border.all(color: const Color(0x1AFFFFFF)),
      ),
      child: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Row(
              children: [
                const Expanded(
                  child: Text(
                    '선택한 작업자',
                    style: TextStyle(fontSize: 11, color: _muted),
                  ),
                ),
                InkResponse(
                  key: const Key('office-actor-card-close'),
                  onTap: onClose,
                  radius: 14,
                  child: const Tooltip(
                    message: '닫기',
                    child: Icon(Icons.close, size: 16, color: _muted),
                  ),
                ),
              ],
            ),
            const SizedBox(height: 10),
            Text(
              name,
              style: const TextStyle(
                fontSize: 20,
                fontWeight: FontWeight.w800,
                color: Colors.white,
              ),
            ),
            const SizedBox(height: 8),
            IntrinsicHeight(
              child: Row(
                children: [
                  Container(width: 3, color: _blue),
                  const SizedBox(width: 8),
                  Text(
                    '현재 상태 ${seat.status.label}',
                    style: const TextStyle(fontSize: 12, color: _blue),
                  ),
                ],
              ),
            ),
            const SizedBox(height: 14),
            Text(
              now,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: const TextStyle(fontSize: 14, color: Colors.white),
            ),
            const SizedBox(height: 14),
            _row('관측 시각', seat.observedAt ?? _unknown),
            _row('구분', role.label),
            _row('실행', seat.sessionId ?? _unknown),
            const SizedBox(height: 10),
            Text(
              title,
              maxLines: 4,
              overflow: TextOverflow.ellipsis,
              style: const TextStyle(
                fontSize: 11.5,
                height: 1.5,
                color: _muted,
              ),
            ),
            const SizedBox(height: 16),
            FilledButton(
              key: const Key('office-actor-card-history'),
              onPressed: canOpen
                  ? () => onOpenHistory!(number, job, seat.title)
                  : null,
              style: FilledButton.styleFrom(
                backgroundColor: const Color(0xFF232733),
                foregroundColor: Colors.white,
                shape: RoundedRectangleBorder(
                  borderRadius: BorderRadius.circular(8),
                  side: const BorderSide(color: Color(0x33FFFFFF)),
                ),
              ),
              child: const Text('작업 이력 · 상세'),
            ),
          ],
        ),
      ),
    );
  }

  Widget _row(String k, String v) => Padding(
    padding: const EdgeInsets.symmetric(vertical: 5),
    child: Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        SizedBox(
          width: 64,
          child: Text(k, style: const TextStyle(fontSize: 11, color: _muted)),
        ),
        Expanded(
          child: Text(
            v,
            style: const TextStyle(fontSize: 11.5, color: Colors.white),
          ),
        ),
      ],
    ),
  );
}
