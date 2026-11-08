import 'package:flutter/material.dart';

import '../theme.dart';

/// 자동화 작업 화면 머리: 제목 · «지금 | 기록» 탭 · 한 줄 설명 · 오른쪽 조작(시안 «기록 탭» · «끝난 뒤»)
typedef HeaderBuilder = Widget Function(String? subtitle, List<Widget> trailing);

class AutomationHeader extends StatelessWidget {
  const AutomationHeader({super.key, required this.tab, required this.onTab, this.subtitle, this.trailing = const []});

  final String tab;
  final ValueChanged<String> onTab;
  final String? subtitle;
  final List<Widget> trailing;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    return Padding(
      padding: const EdgeInsets.fromLTRB(28, 22, 28, 12),
      child: Wrap(
        spacing: 12,
        runSpacing: 10,
        crossAxisAlignment: WrapCrossAlignment.center,
        alignment: WrapAlignment.spaceBetween,
        children: [
          Wrap(
            spacing: 12,
            runSpacing: 6,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              Text('자동화 작업', style: TextStyle(fontSize: 22, fontWeight: FontWeight.w800, color: c.text)),
              _Tabs(tab: tab, onTab: onTab),
              if (subtitle != null && subtitle!.isNotEmpty) Text(subtitle!, style: TextStyle(fontSize: 13, color: c.muted)),
            ],
          ),
          if (trailing.isNotEmpty) Wrap(spacing: 10, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: trailing),
        ],
      ),
    );
  }
}

class _Tabs extends StatelessWidget {
  const _Tabs({required this.tab, required this.onTab});

  final String tab;
  final ValueChanged<String> onTab;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    Widget one(String value, String label) {
      final on = tab == value;
      return Semantics(
        selected: on,
        button: true,
        child: Material(
          key: Key('tab-$value'),
          color: on ? c.text : Colors.transparent,
          borderRadius: BorderRadius.circular(7),
          child: InkWell(
            borderRadius: BorderRadius.circular(7),
            onTap: () => onTab(value),
            child: Container(
              height: 34,
              padding: const EdgeInsets.symmetric(horizontal: 14),
              alignment: Alignment.center,
              child: Text(label, style: TextStyle(fontSize: 13, fontWeight: FontWeight.w700, color: on ? c.background : c.text)),
            ),
          ),
        ),
      );
    }

    return Container(
      padding: const EdgeInsets.all(3),
      decoration: BoxDecoration(color: c.sidebar, borderRadius: BorderRadius.circular(9)),
      child: Row(mainAxisSize: MainAxisSize.min, children: [one('now', '지금'), const SizedBox(width: 2), one('history', '기록')]),
    );
  }
}
