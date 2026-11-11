import 'package:flutter/material.dart';

/// 요약 자리의 글. [maxLines] 줄로 줄이고(«...»), 실제로 잘렸을 때만 마우스를 올리면 전체 글을 말풍선으로 보인다.
/// 누를 상세 화면이 없는 자리에 쓴다(11/11: 줄일 곳은 줄이고, 잘린 글은 볼 길을 둔다).
class FitText extends StatelessWidget {
  const FitText(this.text, {super.key, this.style, this.maxLines = 1, this.textKey});

  final String text;
  final TextStyle? style;
  final int maxLines;

  /// 안쪽 Text 의 키(시험 · 찾기용)
  final Key? textKey;

  @override
  Widget build(BuildContext context) {
    final shown = Text(text, key: textKey, style: style, maxLines: maxLines, overflow: TextOverflow.ellipsis);
    return LayoutBuilder(builder: (context, box) {
      if (!box.hasBoundedWidth) return shown;
      final painter = TextPainter(
        text: TextSpan(text: text, style: DefaultTextStyle.of(context).style.merge(style)),
        maxLines: maxLines,
        textDirection: Directionality.of(context),
        textScaler: MediaQuery.textScalerOf(context),
      )..layout(maxWidth: box.maxWidth);
      final cut = painter.didExceedMaxLines;
      painter.dispose();
      return cut ? Tooltip(message: text, waitDuration: const Duration(milliseconds: 400), child: shown) : shown;
    });
  }
}
