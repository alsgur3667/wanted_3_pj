import 'package:flutter/material.dart';

import '../../api/events.dart';
import '../../state/timeline.dart';
import '../theme.dart';
import 'layout_view.dart';
import 'result_table.dart';

/// 승인 카드. 응답하기 전까지 대화가 멈춰 있다.
class ApprovalCardView extends StatefulWidget {
  const ApprovalCardView({
    super.key,
    required this.card,
    required this.agentName,
    required this.onDecide,
    this.onAnswer,
    this.onRevise,
  });

  final ApprovalCard card;
  final String agentName;
  final void Function(bool approve) onDecide;

  /// 파일 정리 카드(card.layout)에서 질문에 답할 때 · 고칠 부분을 적어 보낼 때
  final void Function(int question, int option)? onAnswer;
  final void Function(String text)? onRevise;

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
    final layout = card.layout;
    final open = (layout?['open'] as num?)?.toInt() ?? 0;
    final locked = layout != null && (open > 0 || card.answering);
    final approveLabel = layout == null ? '승인하고 실행' : (open > 0 ? '이대로 정리 (질문 $open개 남음)' : '이대로 정리');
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
        // 파일 정리 카드는 답할 때마다 구조가 바뀌므로 미리보기 때 요약 대신 지금 구조의 요약을 보인다
        SelectableText(layout?['summary'] as String? ?? card.summary, style: TextStyle(fontSize: 14.5, color: c.text, height: 1.4)),
        if (layout != null) ...[
          const SizedBox(height: 10),
          LayoutView(
            view: layout,
            pending: pending,
            answering: card.answering,
            error: card.layoutError,
            onAnswer: widget.onAnswer ?? (_, _) {},
            onRevise: widget.onRevise ?? (_) {},
          ),
        ] else if (card.table != null) ...[
          const SizedBox(height: 6),
          TextButton.icon(
            style: TextButton.styleFrom(padding: EdgeInsets.zero, foregroundColor: c.muted),
            onPressed: () => setState(() => showTable = !showTable),
            icon: Icon(showTable ? Icons.expand_less : Icons.expand_more, size: 18),
            label: Text(showTable ? '미리보기 접기' : '미리보기 표 보기 (${card.table!.rows.length}줄)'),
          ),
          if (showTable)
            card.table!.columns.length == 2 ? _PreviewList(card.table!) : ResultTable(card.table!),
        ],
        const SizedBox(height: 10),
        Row(mainAxisAlignment: MainAxisAlignment.end, children: [
          if (pending) ...[
            OutlinedButton(onPressed: () => widget.onDecide(false), child: const Text('거절')),
            const SizedBox(width: 8),
            FilledButton(
              style: FilledButton.styleFrom(backgroundColor: c.text, foregroundColor: c.background),
              onPressed: locked ? null : () => widget.onDecide(true),
              child: Text(approveLabel),
            ),
          ] else
            Text(card.decided! ? '✓ 승인함' : '✕ 거절함', style: TextStyle(color: c.muted, fontSize: 13)),
        ]),
      ]),
    );
  }
}

/// 승인 미리보기(칸 이름 | 내용). 가로 스크롤 없이 카드 폭에 맞춰 줄바꿈한다.
/// 내용이 길면(이슈 본문) 12줄 남짓에서 멈추고 그 안에서 세로로 스크롤한다(10/30 결정 B)
class _PreviewList extends StatelessWidget {
  const _PreviewList(this.table);

  final TableData table;
  static const maxValueHeight = 240.0;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    return Container(
      decoration: BoxDecoration(border: Border(top: BorderSide(color: c.border))),
      child: Column(children: [
        for (final row in table.rows)
          Container(
            padding: const EdgeInsets.symmetric(vertical: 8, horizontal: 8),
            decoration: BoxDecoration(border: Border(bottom: BorderSide(color: c.border))),
            child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
              SizedBox(
                width: 96,
                child: Text(row.isEmpty ? '' : row.first,
                    style: TextStyle(color: c.muted, fontSize: 12.5, fontWeight: FontWeight.w600)),
              ),
              Expanded(child: _PreviewValue(label: row.isEmpty ? '' : row.first, text: row.length > 1 ? row[1] : '')),
            ]),
          ),
      ]),
    );
  }
}

class _PreviewValue extends StatefulWidget {
  const _PreviewValue({required this.label, required this.text});

  final String label;
  final String text;

  @override
  State<_PreviewValue> createState() => _PreviewValueState();
}

class _PreviewValueState extends State<_PreviewValue> {
  final scroll = ScrollController();

  @override
  void dispose() {
    scroll.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    return ConstrainedBox(
      key: ValueKey('preview-value-${widget.label}'),
      constraints: const BoxConstraints(maxHeight: _PreviewList.maxValueHeight),
      child: Scrollbar(
        controller: scroll,
        thumbVisibility: true,
        child: SingleChildScrollView(
          controller: scroll,
          padding: const EdgeInsets.only(right: 12), // 스크롤 막대가 글자를 가리지 않게
          child: SelectableText(widget.text, style: TextStyle(color: c.text, fontSize: 12.5, height: 1.45)),
        ),
      ),
    );
  }
}
