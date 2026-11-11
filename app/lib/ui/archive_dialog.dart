import 'package:flutter/material.dart';

import '../state/chat_controller.dart';
import 'theme.dart';

/// «내 대화» 보관함. 보관한 대화를 되돌리거나 완전히 지운다(한 번 묻는다). 프로젝트 채널은 여기 오지 않는다.
class ArchiveDialog extends StatefulWidget {
  const ArchiveDialog({super.key, required this.ctrl});

  final ChatController ctrl;

  @override
  State<ArchiveDialog> createState() => _ArchiveDialogState();
}

class _ArchiveDialogState extends State<ArchiveDialog> {
  List<Map<String, dynamic>>? items;
  String? error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final found = await widget.ctrl.archivedPersonal();
      if (mounted) setState(() => items = found);
    } on Exception catch (e) {
      if (mounted) setState(() => error = '보관함을 불러오지 못했다: $e');
    }
  }

  Future<void> _run(Future<void> Function() action) async {
    try {
      await action();
    } on Exception catch (e) {
      if (mounted) setState(() => error = '$e');
      return;
    }
    await _load();
  }

  Future<void> _delete(Map<String, dynamic> conv) async {
    final ok = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('대화를 완전히 지울까요?'),
        content: Text('«${_title(conv)}»와 그 안의 메시지를 지웁니다. 되돌릴 수 없어요.'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context, false), child: const Text('취소')),
          FilledButton(onPressed: () => Navigator.pop(context, true), child: const Text('삭제')),
        ],
      ),
    );
    if (ok == true) await _run(() => widget.ctrl.deleteArchived(conv['id'] as String));
  }

  String _title(Map<String, dynamic> conv) =>
      (conv['title'] as String?)?.isNotEmpty == true ? conv['title'] as String : '새 대화';

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final found = items;
    return AlertDialog(
      title: const Text('보관함'),
      content: SizedBox(
        width: 460,
        child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text('보관한 내 대화예요. 되돌리면 «내 대화»에 다시 보여요.', style: TextStyle(fontSize: 13, color: c.muted)),
          const SizedBox(height: 10),
          if (found == null && error == null) const LinearProgressIndicator(),
          if (found != null && found.isEmpty) Text('보관한 대화가 없어요', style: TextStyle(fontSize: 14, color: c.muted)),
          if (found != null && found.isNotEmpty)
            ConstrainedBox(
              constraints: const BoxConstraints(maxHeight: 360),
              child: ListView(shrinkWrap: true, children: [
                for (final conv in found)
                  Padding(
                    padding: const EdgeInsets.symmetric(vertical: 2),
                    child: Row(children: [
                      Expanded(
                        child: Text(_title(conv), maxLines: 1, overflow: TextOverflow.ellipsis,
                            style: TextStyle(fontSize: 14, color: c.text)),
                      ),
                      TextButton(
                        onPressed: () => _run(() => widget.ctrl.restorePersonal(conv['id'] as String)),
                        child: const Text('되돌리기'),
                      ),
                      TextButton(
                        onPressed: () => _delete(conv),
                        style: TextButton.styleFrom(foregroundColor: c.danger),
                        child: const Text('완전히 삭제'),
                      ),
                    ]),
                  ),
              ]),
            ),
          if (error != null)
            Padding(
              padding: const EdgeInsets.only(top: 8),
              child: Text(error!, style: TextStyle(fontSize: 13, color: c.danger)),
            ),
        ]),
      ),
      actions: [TextButton(onPressed: () => Navigator.pop(context), child: const Text('닫기'))],
    );
  }
}
