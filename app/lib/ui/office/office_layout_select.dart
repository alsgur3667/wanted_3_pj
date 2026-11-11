import 'package:flutter/material.dart';

import '../glass.dart';
import '../../state/office_controller.dart';
import '../theme.dart';
import 'office_chevron.dart';

/// 사무실 «배치» 선택. 자동화 작업 머리의 오른쪽(사무실 탭)에 놓는다(11/10).
/// 예전에는 사무실 화면이 따로 머리줄 · 선택줄을 가졌는데, 자동화 작업의 탭이 되면서 이 선택만 남겼다.
class OfficeLayoutSelect extends StatelessWidget {
  const OfficeLayoutSelect({super.key, required this.ctrl});

  final OfficeController ctrl;

  static const _names = {
    'a': 'A: 사무실 + 오른쪽 상황판',
    'b': 'B: 위 숫자 카드 + 사무실 + 아래 상세',
  };

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    return ListenableBuilder(
      listenable: ctrl,
      builder: (context, _) {
        final cur = ctrl.layout == 'b' ? 'b' : 'a';
        return Row(
          key: const Key('office-select-bar'),
          mainAxisSize: MainAxisSize.min,
          children: [
            TextButton(
              key: const Key('office-motion'),
              onPressed: () => ctrl.setMotion(!ctrl.motion),
              child: Text(ctrl.motion ? '연출 일시정지' : '연출 재생', style: const TextStyle(fontSize: 13)),
            ),
            const SizedBox(width: 6),
            Text('배치', style: TextStyle(fontSize: 12, color: c.muted)),
            const SizedBox(width: 10),
            ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 300),
              child: PopupMenuButton<String>(
                key: const Key('office-layout-select'),
                tooltip: '',
                color: c.card,
                padding: EdgeInsets.zero,
                onSelected: ctrl.setLayout,
                itemBuilder: (_) => [
                  for (final e in _names.entries)
                    PopupMenuItem<String>(
                      value: e.key,
                      child: Text(e.value, style: TextStyle(fontSize: 13, color: c.text)),
                    ),
                ],
                child: Container(
                  padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
                  decoration: glass(context, radius: 6, shadow: false),
                  child: Row(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Flexible(
                        child: Text(
                          _names[cur]!,
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(fontSize: 13, color: c.text),
                        ),
                      ),
                      const SizedBox(width: 8),
                      OfficeChevron(color: c.muted),
                    ],
                  ),
                ),
              ),
            ),
          ],
        );
      },
    );
  }
}
