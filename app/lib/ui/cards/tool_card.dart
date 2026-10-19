import 'dart:convert';

import 'package:flutter/material.dart';

import '../../state/timeline.dart';
import '../theme.dart';
import 'result_table.dart';

/// 접힌 한 줄: `🔧 파일 정리기 · find_files · 완료`. 누르면 입력과 결과를 펼친다.
class ToolCardView extends StatefulWidget {
  const ToolCardView({super.key, required this.card, required this.agentName});

  final ToolCard card;
  final String agentName;

  @override
  State<ToolCardView> createState() => _ToolCardViewState();
}

class _ToolCardViewState extends State<ToolCardView> {
  bool open = false;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final card = widget.card;
    final (label, color, icon) = switch (card.status) {
      ToolStatus.running => ('실행 중', c.muted, null),
      ToolStatus.ok => ('완료', c.accent, Icons.check_circle_outline),
      ToolStatus.failed => ('실패', c.danger, Icons.error_outline),
      ToolStatus.denied => ('거절됨', c.muted, Icons.block),
    };
    return Container(
      margin: const EdgeInsets.symmetric(vertical: 4),
      decoration: BoxDecoration(
        color: c.card,
        border: Border.all(color: card.status == ToolStatus.failed ? c.danger.withValues(alpha: 0.5) : c.border),
        borderRadius: BorderRadius.circular(10),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          InkWell(
            borderRadius: BorderRadius.circular(10),
            onTap: () => setState(() => open = !open),
            child: Padding(
              padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 9),
              child: Row(children: [
                Icon(Icons.build_outlined, size: 15, color: c.muted),
                const SizedBox(width: 8),
                Flexible(
                  child: Text.rich(
                    TextSpan(children: [
                      TextSpan(text: widget.agentName, style: const TextStyle(fontWeight: FontWeight.w600)),
                      TextSpan(text: '  ·  ${card.tool}', style: TextStyle(color: c.muted, fontFamily: 'Consolas')),
                    ]),
                    style: TextStyle(fontSize: 13, color: c.text),
                    overflow: TextOverflow.ellipsis,
                  ),
                ),
                const SizedBox(width: 10),
                if (icon == null)
                  SizedBox(width: 12, height: 12, child: CircularProgressIndicator(strokeWidth: 1.6, color: color))
                else
                  Icon(icon, size: 15, color: color),
                const SizedBox(width: 4),
                Text(label, style: TextStyle(fontSize: 12, color: color)),
                const Spacer(),
                Icon(open ? Icons.expand_less : Icons.expand_more, size: 18, color: c.muted),
              ]),
            ),
          ),
          if (card.summary.isNotEmpty && !open)
            Padding(
              padding: const EdgeInsets.fromLTRB(35, 0, 12, 10),
              child: Text(card.summary, style: TextStyle(fontSize: 12.5, color: c.muted)),
            ),
          if (open)
            Padding(
              padding: const EdgeInsets.fromLTRB(12, 0, 12, 12),
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                _Label('입력'),
                SelectableText(
                  const JsonEncoder.withIndent('  ').convert(card.args),
                  style: TextStyle(fontFamily: 'Consolas', fontSize: 12, color: c.text),
                ),
                if (card.summary.isNotEmpty) ...[
                  const SizedBox(height: 10),
                  _Label('결과'),
                  SelectableText(card.summary, style: TextStyle(fontSize: 13, color: c.text)),
                ],
                if (card.table != null) ...[const SizedBox(height: 8), ResultTable(card.table!)],
              ]),
            ),
        ],
      ),
    );
  }
}

class _Label extends StatelessWidget {
  const _Label(this.text);
  final String text;

  @override
  Widget build(BuildContext context) => Padding(
        padding: const EdgeInsets.only(bottom: 4),
        child: Text(text, style: TextStyle(fontSize: 11, color: context.colors.muted, fontWeight: FontWeight.w600)),
      );
}
