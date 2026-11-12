import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'package:agent_desktop/api/host_client.dart';
import 'package:agent_desktop/ui/settings_page.dart';
import 'package:agent_desktop/ui/theme.dart';

import 'fake_picker.dart';

/// 설정 · 파일 정리기의 폴더 칸(11/12: 붙여 넣기 대신 «폴더 고르기», 붙여 넣기는 링크로 남긴다)
Map<String, dynamic> agents() => {
      'agents': [
        {
          'id': 'fileflow',
          'name': '파일 정리기',
          'description': 'PC의 파일을 찾고 정리합니다',
          'settings': [
            {'key': 'roots', 'label': '다룰 폴더', 'type': 'folders', 'required': true, 'default': null, 'choices': []},
            {'key': 'destinations', 'label': '보낼 수 있는 곳', 'type': 'folders', 'required': false, 'default': null, 'choices': []},
          ],
          'values': {'roots': [r'C:\Users\user\Downloads'], 'destinations': null},
          'missing': [],
        }
      ],
      'failures': {},
    };

Future<List<Map<String, dynamic>>> open(WidgetTester tester) async {
  tester.view.physicalSize = const Size(1100, 900);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final saved = <Map<String, dynamic>>[];
  final client = HostClient(client: MockClient((r) async {
    if (r.method == 'PUT') {
      final body = (jsonDecode(r.body) as Map).cast<String, dynamic>();
      saved.add(body);
      return http.Response.bytes(utf8.encode(jsonEncode({'values': body['values'], 'missing': []})), 200);
    }
    return http.Response.bytes(utf8.encode(jsonEncode(agents())), 200);
  }));
  await tester.pumpWidget(MaterialApp(theme: buildTheme(Brightness.light), home: SettingsPage(client: client, presetId: 'dev')));
  await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 30)));
  await tester.pump();
  return saved;
}

Future<void> settle(WidgetTester tester) async {
  for (var i = 0; i < 3; i++) {
    await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 20)));
    await tester.pump(const Duration(milliseconds: 100));
  }
}

void main() {
  testWidgets('폴더 고르기로 더한 폴더는 전체 경로로 보이고 저장하면 보낸다', (tester) async {
    final p = usePicker()..nextFolder = r'C:\Users\user\Pictures\정리할 사진';
    final saved = await open(tester);
    expect(find.byKey(const Key('folders-input-roots')), findsNothing, reason: '붙여 넣기 칸은 링크를 눌러야 보인다');
    await tester.tap(find.byKey(const Key('folders-pick-roots')));
    await settle(tester);
    expect(p.titles, ['다룰 폴더 고르기']);
    expect(find.text(r'C:\Users\user\Pictures\정리할 사진'), findsOneWidget, reason: '설정의 폴더 줄은 상세 자리라 줄이지 않는다');
    await tester.tap(find.text('저장'));
    await settle(tester);
    expect((saved.single['values'] as Map)['roots'], [r'C:\Users\user\Downloads', r'C:\Users\user\Pictures\정리할 사진']);
  });

  testWidgets('경로 붙여 넣기 링크를 누르면 붙여 넣기 칸이 열린다', (tester) async {
    usePicker();
    await open(tester);
    await tester.tap(find.byKey(const Key('folders-paste-destinations')));
    await tester.pump();
    await tester.enterText(find.byKey(const Key('folders-input-destinations')), r'"D:\보관"');
    await tester.testTextInput.receiveAction(TextInputAction.done);
    await tester.pump();
    expect(find.text(r'D:\보관'), findsOneWidget);
  });

  testWidgets('선택 창을 못 쓰는 PC 에서는 붙여 넣기 칸을 바로 보인다', (tester) async {
    usePicker(available: false);
    await open(tester);
    expect(find.byKey(const Key('folders-pick-roots')), findsNothing);
    expect(find.byKey(const Key('folders-input-roots')), findsOneWidget);
  });
}
