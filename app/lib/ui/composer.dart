import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import 'theme.dart';

/// 하단 입력창. Enter 전송, Shift+Enter 줄바꿈. 왼쪽 버튼으로 캡처 이미지를 붙인다(OCR로 글자를 읽어 매니저에게 넘긴다).
class Composer extends StatefulWidget {
  const Composer({
    super.key,
    required this.enabled,
    required this.hint,
    required this.onSend,
    this.busy = false,
    this.onStop,
    this.onAttach,
    this.onAttachAudio,
    this.attachments = const [],
    this.onRemoveAttachment,
    this.draft,
    this.draftVersion = 0,
  });

  final bool enabled;
  final String hint;
  final void Function(String text) onSend;

  /// 답을 받는 중이면 보내기 단추 자리에 멈추기 단추를 둔다
  final bool busy;
  final VoidCallback? onStop;

  /// null이면 첨부 버튼을 끈다
  final VoidCallback? onAttach;
  final VoidCallback? onAttachAudio; // 회의 녹음 파일 붙이기(팀 채팅에서 @매니저 와 함께)

  /// 붙여 둔 이미지 경로
  final List<String> attachments;
  final void Function(String path)? onRemoveAttachment;

  /// 시연 대본이 채운 대사. [draftVersion] 이 바뀔 때만 입력칸을 이 글로 바꾼다(사람이 고친 글을 덮지 않게)
  final String? draft;
  final int draftVersion;

  @override
  State<Composer> createState() => _ComposerState();
}

class _ComposerState extends State<Composer> {
  final text = TextEditingController();
  late final focus = FocusNode(onKeyEvent: _onKey);

  @override
  void initState() {
    super.initState();
    // 계정 · 화면이 바뀌면 입력칸이 새로 만들어진다. 그때 남아 있는 시연 대사를 채운다(10/30: 현우 → 지수 #진행에서 빈칸)
    final draft = widget.draft;
    if (draft != null) text.value = TextEditingValue(text: draft, selection: TextSelection.collapsed(offset: draft.length));
  }

  @override
  void didUpdateWidget(Composer old) {
    super.didUpdateWidget(old);
    final draft = widget.draft;
    if (draft != null && widget.draftVersion != old.draftVersion) {
      text.value = TextEditingValue(text: draft, selection: TextSelection.collapsed(offset: draft.length));
      focus.requestFocus();
    }
  }

  @override
  void dispose() {
    text.dispose();
    focus.dispose();
    super.dispose();
  }

  KeyEventResult _onKey(FocusNode node, KeyEvent event) {
    final isEnter =
        event.logicalKey == LogicalKeyboardKey.enter ||
        event.logicalKey == LogicalKeyboardKey.numpadEnter;
    if (event is KeyDownEvent &&
        isEnter &&
        !HardwareKeyboard.instance.isShiftPressed) {
      _submit();
      return KeyEventResult.handled;
    }
    return KeyEventResult.ignored;
  }

  void _submit() {
    if (!widget.enabled || (text.text.trim().isEmpty && widget.attachments.isEmpty)) {
      return;
    }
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
        boxShadow: [
          BoxShadow(
            color: Colors.black.withValues(alpha: 0.04),
            blurRadius: 12,
            offset: const Offset(0, 2),
          ),
        ],
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        mainAxisSize: MainAxisSize.min,
        children: [
          if (widget.attachments.isNotEmpty)
            Padding(
              padding: const EdgeInsets.only(bottom: 8),
              child: Wrap(
                spacing: 6,
                runSpacing: 6,
                children: [
                  for (final path in widget.attachments)
                    InputChip(
                      avatar: Icon(
                        _isAudio(path) ? Icons.graphic_eq : Icons.image_outlined,
                        size: 16,
                        color: c.accent,
                      ),
                      label: Text(
                        path.split(RegExp(r'[\/]')).last,
                        style: TextStyle(fontSize: 12.5, color: c.text),
                      ),
                      onDeleted: widget.onRemoveAttachment == null
                          ? null
                          : () => widget.onRemoveAttachment!(path),
                      visualDensity: VisualDensity.compact,
                    ),
                ],
              ),
            ),
          Row(
            crossAxisAlignment: CrossAxisAlignment.end,
            children: [
              IconButton(
                tooltip: '캡처 · 이미지 붙이기 (글자를 읽어 매니저에게 전해요)',
                onPressed: widget.enabled ? widget.onAttach : null,
                icon: Icon(
                  Icons.add_photo_alternate_outlined,
                  size: 20,
                  color: c.muted,
                ),
              ),
              if (widget.onAttachAudio != null)
                IconButton(
                  tooltip: '회의 녹음 붙이기 (m4a · mp3 · wav — 받아써서 회의록으로 정리해요)',
                  onPressed: widget.enabled ? widget.onAttachAudio : null,
                  icon: Icon(Icons.audio_file_outlined, size: 20, color: c.muted),
                ),
              const SizedBox(width: 4),
              Expanded(
                child: TextField(
                  controller: text,
                  focusNode: focus,
                  enabled: widget.enabled,
                  minLines: 1,
                  maxLines: 8,
                  style: TextStyle(fontSize: 15, color: c.text),
                  decoration: InputDecoration.collapsed(
                    hintText: widget.hint,
                    hintStyle: TextStyle(color: c.muted),
                  ),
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
                  if (widget.busy && widget.onStop != null) {
                    return IconButton.filled(
                      tooltip: '답 멈추기',
                      style: IconButton.styleFrom(
                        backgroundColor: c.text,
                        foregroundColor: c.background,
                        minimumSize: const Size(34, 34),
                      ),
                      onPressed: widget.onStop,
                      icon: const Icon(Icons.stop, size: 18),
                    );
                  }
                  final ready =
                      widget.enabled &&
                      (text.text.trim().isNotEmpty ||
                          widget.attachments.isNotEmpty);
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
            ],
          ),
        ],
      ),
    );
  }
}

bool _isAudio(String path) => RegExp(r'\.(m4a|mp3|wav|webm|ogg)$', caseSensitive: false).hasMatch(path);
