import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_markdown_plus/flutter_markdown_plus.dart';

import '../theme.dart';
import 'marks.dart';

/// 보고서 md 를 원문 기호 없이 그린다: 맨 앞 머리 + «## » 절마다 패널, 표 · 목록 · 글자 링크.
/// 실행 보고서 화면과 사무실 «일일 보고» 가 같이 쓴다(11/11).
class ReportMarkdown extends StatelessWidget {
  const ReportMarkdown(this.text, {super.key, this.panels = true});

  final String text;

  /// 거짓이면 «## » 절을 패널로 나누지 않고 한 덩어리로 그린다(이슈 본문 미리보기)
  final bool panels;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final sheet = MarkdownStyleSheet.fromTheme(Theme.of(context)).copyWith(
      h1: TextStyle(fontSize: 22, fontWeight: FontWeight.w800, color: c.text),
      h2: TextStyle(fontSize: 15, fontWeight: FontWeight.w800, color: c.text),
      h3: TextStyle(fontSize: 14, fontWeight: FontWeight.w800, color: c.text),
      p: TextStyle(fontSize: 14, height: 1.6, color: c.text),
      listBullet: TextStyle(fontSize: 13, color: c.text),
      tableHead: TextStyle(fontSize: 12, fontWeight: FontWeight.w700, color: softText(context)),
      tableBody: TextStyle(fontSize: 13, color: c.text),
      tableBorder: TableBorder(horizontalInside: BorderSide(color: c.border), bottom: BorderSide(color: c.border), top: BorderSide(color: c.border)),
      tableCellsPadding: const EdgeInsets.symmetric(horizontal: 10, vertical: 7),
      code: TextStyle(fontFamily: mono, fontFamilyFallback: monoFallback, fontSize: 12.5, color: c.text, backgroundColor: c.sidebar),
      a: TextStyle(color: linkColor(context), decoration: TextDecoration.underline),
      h2Padding: const EdgeInsets.only(bottom: 4),
      tableHeadAlign: TextAlign.left,
    );
    Widget markdown(String text) => MarkdownBody(
          data: text,
          styleSheet: sheet,
          onTapLink: (text, href, title) {
            if (href != null) unawaited(openGithub(href));
          },
        );
    if (!panels) return markdown(text);
    final parts = splitSections(text);
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      if (parts.head.trim().isNotEmpty) Padding(padding: const EdgeInsets.only(bottom: 4), child: markdown(parts.head)),
      for (final s in parts.sections) ...[
        const SizedBox(height: 13),
        Panel(padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 13), child: markdown(s)),
      ],
    ]);
  }
}

/// 마크다운을 맨 앞 머리(첫 «## » 앞)와 «## » 절들로 나눈다. 코드 블록 안의 «## »는 나누지 않는다
({String head, List<String> sections}) splitSections(String text) {
  final head = StringBuffer();
  final sections = <StringBuffer>[];
  var fence = false;
  for (final line in text.split('\n')) {
    if (line.trimLeft().startsWith('```')) fence = !fence;
    if (!fence && line.startsWith('## ')) sections.add(StringBuffer());
    (sections.isEmpty ? head : sections.last).writeln(line);
  }
  return (head: head.toString(), sections: [for (final s in sections) s.toString()]);
}
