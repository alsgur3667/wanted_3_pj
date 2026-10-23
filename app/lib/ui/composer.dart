import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import 'theme.dart';

/// 하단 입력창. Enter 전송, Shift+Enter 줄바꿈.
class Composer extends StatefulWidget {
  const Composer({super.key, required this.enabled, required this.hint, required this.onSend});

  final bool enabled;
  final String hint;
  final void Function(String text) onSend;

  @override
  State<Composer> createState() => _ComposerState();
}

class _ComposerState extends State<Composer> {
  final text = TextEditingController();
  late final focus = FocusNode(onKeyEvent: _onKey);

  @override
  void dispose() {
    text.dispose();
    focus.dispose();
    super.dispose();
  }

  KeyEventResult _onKey(FocusNode node, KeyEvent event) {
    final isEnter = event.logicalKey == LogicalKeyboardKey.enter || event.logicalKey == LogicalKeyboardKey.numpadEnter;
    if (event is KeyDownEvent && isEnter && !HardwareKeyboard.instance.isShiftPressed) {
      _submit();
      return KeyEventResult.handled;
    }
    return KeyEventResult.ignored;
  }

  void _submit() {
    if (!widget.enabled || text.text.trim().isEmpty) return;
    widget.onSend(text.text);
    text.clear();
  }

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    return Container(
      padding: const EdgeInsets.fromLTRB(16, 10, 10, 10),
      decoration: BoxDecoration(
        color: c.card,
        border: Border.all(color: c.border),
        borderRadius: BorderRadius.circular(18),
        boxShadow: [BoxShadow(color: Colors.black.withValues(alpha: 0.04), blurRadius: 12, offset: const Offset(0, 2))],
      ),
      child: Row(crossAxisAlignment: CrossAxisAlignment.end, children: [
        Expanded(
          child: TextField(
            controller: text,
            focusNode: focus,
            enabled: widget.enabled,
            minLines: 1,
            maxLines: 8,
            style: TextStyle(fontSize: 15, color: c.text),
            decoration: InputDecoration.collapsed(hintText: widget.hint, hintStyle: TextStyle(color: c.muted)),
          ),
        ),
        const SizedBox(width: 4),
        // 음성 입력 자리: 회의 서기(STT)가 붙으면 켠다
        IconButton(
          tooltip: '음성 입력 — STT 연결 전',
          onPressed: null,
          icon: Icon(Icons.mic_none, size: 20, color: c.muted),
        ),
        const SizedBox(width: 4),
        ListenableBuilder(
          listenable: text,
          builder: (context, _) {
            final ready = widget.enabled && text.text.trim().isNotEmpty;
            return IconButton.filled(
              tooltip: '보내기 (Enter)',
              style: IconButton.styleFrom(
                backgroundColor: ready ? c.text : c.border,
                foregroundColor: c.background,
                minimumSize: const Size(34, 34),
              ),
              onPressed: ready ? _submit : null,
              icon: const Icon(Icons.arrow_upward, size: 18),
            );
          },
        ),
      ]),
    );
  }
}
