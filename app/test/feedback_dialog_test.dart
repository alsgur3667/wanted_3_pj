import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'package:agent_desktop/api/host_client.dart';
import 'package:agent_desktop/platform/app_version.dart';
import 'package:agent_desktop/platform/folder_opener.dart';
import 'package:agent_desktop/ui/feedback_dialog.dart';
import 'package:agent_desktop/ui/settings_page.dart';
import 'package:agent_desktop/ui/theme.dart';

import 'fake_picker.dart';

/// 앱 «의견 보내기»(11/16 공유용 배포본): 글 · 담길 내용 미리 보기 · 기록 빼기 · 폴더 고르기 · 저장
class FakeFeedbackHost {
  final posted = <Map<String, dynamic>>[];
  int bundleStatus = 200;

  late final client = HostClient(client: MockClient((r) async {
    final path = r.url.path;
    if (path == '/feedback/preview' || path == '/feedback/bundle') {
      final body = (jsonDecode(r.body) as Map).cast<String, dynamic>();
      posted.add({'path': path, ...body});
      if (path == '/feedback/bundle') {
        if (bundleStatus != 200) return _reply({'detail': '저장할 폴더가 없어요. 폴더를 다시 골라 주세요'}, bundleStatus);
        return _reply({'path': '${body['dest']}\\AIAgency-의견-20261116-120000.zip'});
      }
      return _reply({
        'files': {
          '의견.txt': body['text'],
          '진단.json': '{"python": "3.11.9"}',
          if (body['include_log'] == true) '호스트기록.txt': 'INFO: "GET /status HTTP/1.1" 200 OK',
        }
      });
    }
    return _reply({'agents': [], 'failures': {}});
  }));

  static http.Response _reply(Object body, [int code = 200]) => http.Response.bytes(utf8.encode(jsonEncode(body)), code);
}

Future<FakeFeedbackHost> openDialog(WidgetTester tester) async {
  tester.view.physicalSize = const Size(1200, 900);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final host = FakeFeedbackHost();
  await tester.pumpWidget(MaterialApp(
    theme: buildTheme(Brightness.light),
    home: Scaffold(body: Builder(builder: (context) => TextButton(onPressed: () => showFeedbackDialog(context, host.client), child: const Text('열기')))),
  ));
  await tester.tap(find.text('열기'));
  await tester.pumpAndSettle();
  return host;
}

Future<void> settle(WidgetTester tester) async {
  await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 30)));
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('글을 쓰고 폴더를 골라야 저장할 수 있다', (tester) async {
    final picker = usePicker()..nextFolder = r'D:\보낼 것';
    await openDialog(tester);
    expect(tester.widget<FilledButton>(find.byKey(const Key('fb-save'))).onPressed, isNull);
    await tester.enterText(find.byKey(const Key('fb-text')), '단추가 안 눌려요');
    await tester.pump();
    expect(tester.widget<FilledButton>(find.byKey(const Key('fb-save'))).onPressed, isNull, reason: '폴더를 아직 안 골랐다');
    await tester.tap(find.byKey(const Key('fb-pick')));
    await settle(tester);
    expect(picker.titles.single, contains('저장할 폴더'));
    expect(find.text(r'D:\보낼 것'), findsOneWidget);
    expect(tester.widget<FilledButton>(find.byKey(const Key('fb-save'))).onPressed, isNotNull);
  });

  testWidgets('저장하면 고른 폴더 · 글 · 기록 담기 여부를 보내고, 경로와 «폴더 열기» 를 보인다', (tester) async {
    usePicker().nextFolder = r'D:\보낼 것';
    final opened = <String>[];
    final before = openFolder;
    openFolder = (path) async => opened.add(path);
    addTearDown(() => openFolder = before);
    final host = await openDialog(tester);
    await tester.enterText(find.byKey(const Key('fb-text')), '단추가 안 눌려요');
    await tester.tap(find.byKey(const Key('fb-pick')));
    await settle(tester);
    await tester.tap(find.byKey(const Key('fb-save')));
    await settle(tester);
    expect(host.posted.last, {'path': '/feedback/bundle', 'text': '단추가 안 눌려요', 'app_version': appVersion, 'include_log': true, 'dest': r'D:\보낼 것'});
    expect(find.textContaining('AIAgency-의견-20261116-120000.zip'), findsOneWidget);
    expect(find.textContaining('카톡 · 메일로 보내 주세요'), findsOneWidget);
    await tester.tap(find.byKey(const Key('fb-open')));
    await tester.pump();
    expect(opened, [r'D:\보낼 것']);
  });

  testWidgets('«담길 내용 보기» 는 미리 보기를 보이고, 기록을 빼면 기록 없이 보낸다', (tester) async {
    usePicker();
    final host = await openDialog(tester);
    await tester.enterText(find.byKey(const Key('fb-text')), '의견');
    await tester.tap(find.byKey(const Key('fb-preview')));
    await settle(tester);
    expect(find.textContaining('호스트기록.txt'), findsOneWidget);
    expect(find.textContaining('GET /status'), findsOneWidget);
    await tester.tap(find.byKey(const Key('fb-include-log')));
    await tester.pump();
    await tester.tap(find.byKey(const Key('fb-preview')));
    await settle(tester);
    expect(host.posted.last['include_log'], isFalse);
    expect(find.textContaining('호스트기록.txt'), findsNothing);
  });

  testWidgets('호스트가 거절하면 이유를 보인다', (tester) async {
    usePicker().nextFolder = r'D:\없음';
    final host = await openDialog(tester);
    host.bundleStatus = 422;
    await tester.enterText(find.byKey(const Key('fb-text')), '의견');
    await tester.tap(find.byKey(const Key('fb-pick')));
    await settle(tester);
    await tester.tap(find.byKey(const Key('fb-save')));
    await settle(tester);
    expect(find.textContaining('저장할 폴더가 없어요'), findsOneWidget);
  });

  testWidgets('설정 맨 위에 «의견 보내기» 가 있고 누르면 창이 열린다', (tester) async {
    usePicker();
    tester.view.physicalSize = const Size(1200, 900);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final host = FakeFeedbackHost();
    await tester.pumpWidget(MaterialApp(theme: buildTheme(Brightness.light), home: SettingsPage(client: host.client, presetId: 'dev')));
    await settle(tester);
    await tester.tap(find.byKey(const Key('feedback-open')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('fb-text')), findsOneWidget);
  });
}
