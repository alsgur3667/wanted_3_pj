import 'package:flutter/material.dart';

import '../platform/exit_flow.dart';

/// 설정 «X 버튼을 누르면 완전히 종료» 를 켠 뒤 X 를 누르면 한 번 더 묻는다(11/13). «종료» 면 참
Future<bool> confirmExit(BuildContext context, int running) async {
  final yes = await showDialog<bool>(
    context: context,
    builder: (context) => AlertDialog(
      title: const Text('프로그램을 완전히 종료할까요?'),
      content: Text(exitMessage(running)),
      actions: [
        TextButton(key: const Key('exit-cancel'), onPressed: () => Navigator.of(context).pop(false), child: const Text('취소')),
        FilledButton(key: const Key('exit-confirm'), onPressed: () => Navigator.of(context).pop(true), child: const Text('종료')),
      ],
    ),
  );
  return yes ?? false;
}
