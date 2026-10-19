import 'package:flutter/material.dart';

import '../../state/timeline.dart';
import '../theme.dart';
import 'result_table.dart';

/// 승인 카드. 응답하기 전까지 대화가 멈춰 있다.
class ApprovalCardView extends StatefulWidget {
  const ApprovalCardView({super.key, required this.card, required this.agentName, required this.onDecide});

  final ApprovalCard card;
  final String agentName;
  final void Function(bool approve) onDecide;

  @override
  State<ApprovalCardView> createState() => _ApprovalCardViewState();
}

class _ApprovalCardViewState extends State<ApprovalCardView> {
  bool showTable = false;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final card = widget.card;
    final pending = card.decided == null;
    return Container(
      margin: const EdgeInsets.symmetric(vertical: 6),
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        color: c.card,
        border: Border.all(color: pending ? c.accent : c.border, width: pending ? 1.5 : 1),
        borderRadius: BorderRadius.circular(12),
      ),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Row(children: [
          Icon(Icons.shield_outlined, size: 16, color: c.accent),
          const SizedBox(width: 6),
          Text('승인 필요', style: TextStyle(fontWeight: FontWeight.w700, color: c.accent, fontSize: 13)),
          Text('  ·  ${widget.agentName}', style: TextStyle(color: c.muted, fontSize: 13)),
        ]),
        const SizedBox(height: 8),
        SelectableText(card.summary, style: TextStyle(fontSize: 14.5, color: c.text, height: 1.4)),
        if (card.table != null) ...[
          const SizedBox(height: 6),
          TextButton.icon(
            style: TextButton.styleFrom(padding: EdgeInsets.zero, foregroundColor: c.muted),
            onPressed: () => setState(() => showTable = !showTable),
            icon: Icon(showTable ? Icons.expand_less : Icons.expand_more, size: 18),
            label: Text(showTable ? '미리보기 접기' : '미리보기 표 보기 (${card.table!.rows.length}줄)'),
          ),
          if (showTable) ResultTable(card.table!),
        ],
        const SizedBox(height: 10),
        Row(mainAxisAlignment: MainAxisAlignment.end, children: [
          if (pending) ...[
            OutlinedButton(onPressed: () => widget.onDecide(false), child: const Text('거절')),
            const SizedBox(width: 8),
            FilledButton(
              style: FilledButton.styleFrom(backgroundColor: c.text, foregroundColor: c.background),
              onPressed: () => widget.onDecide(true),
              child: const Text('승인하고 실행'),
            ),
          ] else
            Text(card.decided! ? '✓ 승인함' : '✕ 거절함', style: TextStyle(color: c.muted, fontSize: 13)),
        ]),
      ]),
    );
  }
}
