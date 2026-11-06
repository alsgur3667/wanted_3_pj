import 'package:flutter/material.dart';

import '../theme.dart';

const _newColor = Color(0xFF2BB673);
const _askColor = Color(0x40F2C94C);

/// 파일 정리 승인 카드의 본문: 정리 전 · 후 나무, 매니저 질문, 고칠 부분 입력칸.
/// view 는 호스트 layout.view() JSON 그대로다(before · after · questions · open · root).
class LayoutView extends StatefulWidget {
  const LayoutView({
    super.key,
    required this.view,
    required this.pending,
    required this.answering,
    this.error,
    required this.onAnswer,
    required this.onRevise,
  });

  final Map<String, dynamic> view;

  /// 아직 승인 · 거절 전인지. 끝났으면 보기와 입력칸을 잠근다
  final bool pending;

  /// 답을 보내는 중인지. 그동안 보기를 잠근다
  final bool answering;
  final String? error;

  /// question 은 질문 id(1부터), option 은 보기 순서(0부터)
  final void Function(int question, int option) onAnswer;
  final void Function(String text) onRevise;

  /// 이 폭 이상이면 전 · 후 나무를 나란히 놓는다
  static const wideWidth = 600.0;

  @override
  State<LayoutView> createState() => _LayoutViewState();
}

class _LayoutViewState extends State<LayoutView> {
  final input = TextEditingController();

  @override
  void dispose() {
    input.dispose();
    super.dispose();
  }

  void _submit() {
    final text = input.text.trim();
    if (text.isEmpty || !widget.pending) return;
    input.clear();
    widget.onRevise(text);
  }

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final view = widget.view;
    final before = _Tree(title: '정리 전', subtitle: view['root'] as String?, nodes: _nodes(view['before']));
    final after = _Tree(title: '정리 후', nodes: _nodes(view['after']));
    final questions = _nodes(view['questions']);
    final canAnswer = widget.pending && !widget.answering;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      LayoutBuilder(
        builder: (context, box) => box.maxWidth >= LayoutView.wideWidth
            ? Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Expanded(child: before),
                const SizedBox(width: 12),
                Expanded(child: after),
              ])
            : Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                before,
                const SizedBox(height: 10),
                after,
              ]),
      ),
      for (final q in questions) ...[
        const SizedBox(height: 10),
        _Question(question: q, enabled: canAnswer, onAnswer: widget.onAnswer),
      ],
      if (widget.error != null) ...[
        const SizedBox(height: 8),
        Text(widget.error!, style: TextStyle(color: c.danger, fontSize: 13)),
      ],
      if (widget.pending) ...[
        const SizedBox(height: 10),
        TextField(
          controller: input,
          enabled: !widget.answering,
          textInputAction: TextInputAction.send,
          onSubmitted: (_) => _submit(),
          style: TextStyle(fontSize: 13.5, color: c.text),
          decoration: InputDecoration(
            isDense: true,
            hintText: '그 밖에 고칠 부분을 말해 주세요',
            suffixIcon: IconButton(icon: const Icon(Icons.send, size: 18), onPressed: _submit),
          ),
        ),
      ],
    ]);
  }
}

List<Map<String, dynamic>> _nodes(Object? list) => [
      for (final n in list as List? ?? const [])
        if (n is Map) n.cast<String, dynamic>(),
    ];

/// 나무 한 벌(제목 + 들여 쓴 줄들)
class _Tree extends StatelessWidget {
  const _Tree({required this.title, this.subtitle, required this.nodes});

  final String title;
  final String? subtitle;
  final List<Map<String, dynamic>> nodes;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final rows = <Widget>[];
    void walk(List<Map<String, dynamic>> list, int depth) {
      for (final n in list) {
        rows.add(_NodeRow(node: n, depth: depth));
        walk(_nodes(n['children']), depth + 1);
      }
    }

    walk(nodes, 0);
    return Container(
      padding: const EdgeInsets.all(10),
      decoration: BoxDecoration(border: Border.all(color: c.border), borderRadius: BorderRadius.circular(8)),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text(title, style: TextStyle(fontWeight: FontWeight.w700, fontSize: 13, color: c.text)),
        if (subtitle != null) Text(subtitle!, style: TextStyle(fontSize: 11.5, color: c.muted)),
        const SizedBox(height: 6),
        ...rows,
      ]),
    );
  }
}

/// 나무 한 줄. mark 에 따라 new 초록 굵게 · bundle 자물쇠 · ask 노란 바탕 · keep · remain 흐리게
class _NodeRow extends StatelessWidget {
  const _NodeRow({required this.node, required this.depth});

  final Map<String, dynamic> node;
  final int depth;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final mark = node['mark'] as String?;
    final dir = node['dir'] == true;
    final note = node['note'] as String?;
    final dim = mark == 'keep' || mark == 'remain';
    final color = mark == 'new' ? _newColor : (dim ? c.muted : c.text);
    final icon = mark == 'bundle' ? Icons.lock_outline : (dir ? Icons.folder_outlined : Icons.insert_drive_file_outlined);
    return Container(
      margin: EdgeInsets.only(left: depth * 16.0, bottom: 2),
      padding: const EdgeInsets.symmetric(horizontal: 4, vertical: 2),
      decoration: mark == 'ask' ? BoxDecoration(color: _askColor, borderRadius: BorderRadius.circular(4)) : null,
      child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Icon(icon, size: 15, color: color),
        const SizedBox(width: 5),
        Flexible(
          child: Text(node['name']?.toString() ?? '',
              style: TextStyle(
                  fontSize: 13, color: color, fontWeight: mark == 'new' ? FontWeight.w700 : FontWeight.normal)),
        ),
        if (note != null && note.isNotEmpty) ...[
          const SizedBox(width: 6),
          Flexible(child: Text(note, style: TextStyle(fontSize: 12, color: c.muted))),
        ],
      ]),
    );
  }
}

/// 매니저 질문 하나: 번호 · 문장 · 보기 칩(고른 것은 채움)
class _Question extends StatelessWidget {
  const _Question({required this.question, required this.enabled, required this.onAnswer});

  final Map<String, dynamic> question;
  final bool enabled;
  final void Function(int question, int option) onAnswer;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final id = (question['id'] as num).toInt();
    final choice = (question['choice'] as num?)?.toInt();
    final options = [for (final o in question['options'] as List? ?? const []) o.toString()];
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text('$id. ', style: TextStyle(fontWeight: FontWeight.w700, fontSize: 13.5, color: c.accent)),
        Expanded(child: Text(question['text']?.toString() ?? '', style: TextStyle(fontSize: 13.5, color: c.text))),
      ]),
      const SizedBox(height: 6),
      Wrap(spacing: 6, runSpacing: 6, children: [
        for (var i = 0; i < options.length; i++)
          ChoiceChip(
            label: Text(options[i]),
            selected: choice == i,
            onSelected: enabled ? (_) => onAnswer(id, i) : null,
          ),
      ]),
    ]);
  }
}
