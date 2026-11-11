import 'package:flutter/material.dart';

/// MaterialApp.builder 로 쓴다. 모든 화면과 대화상자를 선택 영역 하나로 감싸, 글을 어디서나 끌어서 고르고 복사하게 한다(11/11).
/// 선택 손잡이 · 복사 메뉴를 띄울 Overlay 가 Navigator 바깥에 필요해 여기서 하나 만든다.
Widget appBuilder(BuildContext context, Widget? child) => _SelectableRoot(child: child ?? const SizedBox());

class _SelectableRoot extends StatefulWidget {
  const _SelectableRoot({required this.child});

  final Widget child;

  @override
  State<_SelectableRoot> createState() => _SelectableRootState();
}

class _SelectableRootState extends State<_SelectableRoot> {
  late final OverlayEntry _entry = OverlayEntry(builder: (_) => SelectionArea(child: widget.child));

  @override
  void didUpdateWidget(_SelectableRoot old) {
    super.didUpdateWidget(old);
    if (old.child != widget.child) _entry.markNeedsBuild();
  }

  @override
  void dispose() {
    _entry.remove();
    _entry.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Overlay(initialEntries: [_entry]);
}
