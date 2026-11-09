import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:agent_desktop/ui/glass.dart';
import 'package:agent_desktop/ui/theme.dart';

Widget _app(Brightness b, Widget child) => MaterialApp(
      theme: buildTheme(b),
      home: Scaffold(body: Center(child: child)),
    );

void main() {
  test('유리 상자는 여백을 더하지 않고, 둥근 모서리대로 자른다', () {
    const d = GlassDecoration(brightness: Brightness.dark, radius: 12, fill: Colors.black, rim: Colors.white);
    expect(d.padding, EdgeInsets.zero);
    final path = d.getClipPath(const Rect.fromLTWH(0, 0, 100, 40), TextDirection.ltr);
    expect(path.contains(const Offset(50, 20)), isTrue);
    expect(path.contains(const Offset(0.5, 0.5)), isFalse); // 모서리는 잘린다
  });

  for (final b in Brightness.values) {
    testWidgets('$b 모드에서 유리 상자 · 떠 있는 유리 · 유리 대화 상자가 그려진다', (tester) async {
      await tester.pumpWidget(_app(
        b,
        Builder(builder: (context) {
          return Column(mainAxisSize: MainAxisSize.min, children: [
            Container(width: 200, height: 60, decoration: glass(context, radius: 16)),
            Container(width: 80, height: 24, decoration: glass(context, radius: 6, tint: Colors.red)),
            const FloatingGlass(radius: 18, child: SizedBox(width: 200, height: 40)),
            Builder(builder: (ctx) => TextButton(
                  onPressed: () => showDialog(context: ctx, builder: (_) => const AlertDialog(content: Text('유리'))),
                  child: const Text('열기'),
                )),
          ]);
        }),
      ));
      expect(find.byType(BackdropFilter), findsOneWidget);
      await tester.tap(find.text('열기'));
      await tester.pumpAndSettle();
      expect(find.text('유리'), findsOneWidget);
      expect(Theme.of(tester.element(find.text('유리'))).dialogTheme.shape, isA<GlassBorder>());
      expect(tester.takeException(), isNull);
    });
  }

  test('ui 폴더의 둥근 상자는 모두 유리를 쓴다 (BoxDecoration에 borderRadius가 남지 않는다)', () {
    // 글자 강조처럼 상자가 아닌 것만 예외로 둔다
    const allowed = {'layout_view.dart': 1};
    final left = <String, int>{};
    for (final f in Directory('lib/ui').listSync(recursive: true).whereType<File>()) {
      if (!f.path.endsWith('.dart') || f.path.endsWith('glass.dart')) continue;
      final src = f.readAsStringSync();
      var n = 0;
      for (final m in 'BoxDecoration('.allMatches(src)) {
        var depth = 0, i = m.end - 1;
        do {
          if (src[i] == '(') depth++;
          if (src[i] == ')') depth--;
          i++;
        } while (depth > 0);
        if (src.substring(m.start, i).contains('borderRadius')) n++;
      }
      final name = f.uri.pathSegments.last;
      if (n > (allowed[name] ?? 0)) left[name] = n;
    }
    expect(left, isEmpty);
  });

  test('ui 폴더에 단색으로 칠한 Material 상자가 남지 않는다', () {
    // 유리를 쓰는 상자의 Material은 물결 효과만 맡고 색은 투명해야 한다
    final left = <String>[];
    for (final f in Directory('lib/ui').listSync(recursive: true).whereType<File>()) {
      if (!f.path.endsWith('.dart')) continue;
      final lines = f.readAsLinesSync();
      for (var i = 0; i < lines.length - 1; i++) {
        if (!lines[i].trimRight().endsWith('Material(')) continue;
        final next = lines[i + 1].trim();
        if (next.startsWith('color: c.') || next.startsWith('color: selected')) left.add('${f.uri.pathSegments.last}:${i + 2}');
      }
    }
    expect(left, isEmpty);
  });
}
