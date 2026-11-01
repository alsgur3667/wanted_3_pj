import 'package:flutter/material.dart';

import '../state/chat_controller.dart';
import '../state/demo_script.dart';
import 'theme.dart';

/// 시연 패널(오른쪽 아래). 대본을 고르고 «다음 대사»를 누르면 계정 · 채널 · 첨부 · 대사를 채운다.
/// 보내기(Enter)와 승인은 발표자가 평소처럼 한다. 접으면 «시연» 단추만 남는다.
class DemoPanel extends StatefulWidget {
  const DemoPanel({super.key, required this.ctrl, required this.scripts, required this.root});

  final ChatController ctrl;
  final List<DemoScript> scripts;

  /// 저장소 루트(대본의 첨부 경로 기준)
  final String root;

  @override
  State<DemoPanel> createState() => _DemoPanelState();
}

class _DemoPanelState extends State<DemoPanel> {
  int script = 0;
  int done = 0; // 적용한 장면 수
  bool open = true;
  bool working = false;
  String? warning;

  DemoScript get current => widget.scripts[script];

  Future<void> _next() async {
    if (working || done >= current.steps.length) return;
    setState(() => working = true);
    final message = await widget.ctrl.applyDemoStep(current.steps[done], root: widget.root);
    if (!mounted) return;
    setState(() {
      working = false;
      warning = message;
      done++;
    });
  }

  /// 지금 프로젝트의 채널 · 팀 채팅을 비운다. 한 번 묻는다. 시연 저장소(GitHub)의 이슈는 지우지 않는다
  Future<void> _clear() async {
    final name = widget.ctrl.project?['name'] ?? '지금 프로젝트';
    final ok = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('대화를 비울까요?'),
        content: Text('«$name»의 채널과 팀 채팅 메시지를 모두 지우고, 내 대화(보관함 포함)도 모두 지웁니다.\n'
            '시연 저장소(GitHub) · Notion 에 남은 것은 그대로입니다.'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context, false), child: const Text('취소')),
          FilledButton(onPressed: () => Navigator.pop(context, true), child: const Text('비우기')),
        ],
      ),
    );
    if (ok != true || !mounted) return;
    setState(() => working = true);
    String message;
    try {
      message = '메시지 ${await widget.ctrl.clearProjectChats()}개를 지웠다';
    } on Exception catch (e) {
      message = '비우지 못했다: $e';
    }
    if (!mounted) return;
    setState(() {
      working = false;
      warning = message;
      done = 0;
    });
  }

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).extension<AppColors>();
    final border = colors?.border ?? Colors.black26;
    final muted = colors?.muted ?? Colors.black54;
    if (!open) {
      return OutlinedButton.icon(
        onPressed: () => setState(() => open = true),
        icon: const Icon(Icons.slideshow_outlined, size: 18),
        label: const Text('시연'),
      );
    }
    final step = done == 0 ? null : current.steps[done - 1];
    return Material(
      elevation: 6,
      borderRadius: BorderRadius.circular(14),
      color: colors?.card ?? Theme.of(context).colorScheme.surface,
      child: Container(
        width: 320,
        padding: const EdgeInsets.fromLTRB(14, 8, 8, 12),
        decoration: BoxDecoration(border: Border.all(color: border), borderRadius: BorderRadius.circular(14)),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                const Icon(Icons.slideshow_outlined, size: 18),
                const SizedBox(width: 8),
                Expanded(
                  child: DropdownButton<int>(
                    value: script,
                    isExpanded: true,
                    underline: const SizedBox.shrink(),
                    items: [
                      for (var i = 0; i < widget.scripts.length; i++)
                        DropdownMenuItem(value: i, child: Text(widget.scripts[i].title, overflow: TextOverflow.ellipsis)),
                    ],
                    onChanged: (i) => setState(() {
                      script = i ?? 0;
                      done = 0;
                      warning = null;
                    }),
                  ),
                ),
                IconButton(
                  tooltip: '대화 비우기',
                  icon: const Icon(Icons.cleaning_services_outlined, size: 18),
                  onPressed: working ? null : _clear,
                ),
                IconButton(
                  tooltip: '접기',
                  icon: const Icon(Icons.close_fullscreen, size: 18),
                  onPressed: () => setState(() => open = false),
                ),
              ],
            ),
            if (step != null) ...[
              Text('«${step.text}»', maxLines: 2, overflow: TextOverflow.ellipsis,
                  style: const TextStyle(fontSize: 13, fontWeight: FontWeight.w600)),
              if (step.note.isNotEmpty)
                Padding(
                  padding: const EdgeInsets.only(top: 2),
                  child: Text(step.note, style: TextStyle(fontSize: 13, color: muted)),
                ),
            ],
            if (warning != null)
              Padding(
                padding: const EdgeInsets.only(top: 4),
                child: Text(warning!, style: TextStyle(fontSize: 13, color: colors?.danger ?? Colors.red)),
              ),
            const SizedBox(height: 8),
            Wrap(
              spacing: 6,
              runSpacing: 4,
              children: [
                FilledButton(
                  onPressed: working || done >= current.steps.length ? null : _next,
                  child: Text('다음 대사 ($done / ${current.steps.length})'),
                ),
                TextButton(
                  onPressed: () => setState(() {
                    done = 0;
                    warning = null;
                  }),
                  child: const Text('처음부터'),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}
