import 'dart:convert';
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'package:agent_desktop/api/host_client.dart';
import 'package:agent_desktop/state/automation_controller.dart';
import 'package:agent_desktop/state/office_controller.dart';
import 'package:agent_desktop/ui/office/office_page.dart';
import 'package:agent_desktop/ui/theme.dart';

void main() {
  setUpAll(() async {
    final path = Platform.environment['AUTO_SHOT_FONT'];
    if (path == null || path.isEmpty) return;
    for (final f in ['Malgun Gothic', 'Roboto']) {
      await (FontLoader(f)..addFont(Future.value(ByteData.sublistView(File(path).readAsBytesSync())))).load();
    }
  });

  testWidgets('사무실 배치 B 전체 촬영', (tester) async {
    tester.view.physicalSize = const Size(1600, 2400);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final client = HostClient(client: MockClient((req) async {
      final p = req.url.path;
      Object body = {'layout': 'b'};
      if (p == '/automation/summary') {
        body = {'running': 1, 'waiting': 0, 'latest': 'r1'};
      } else if (p == '/automation/runs/r1') {
        Map<String, dynamic> it(int n, String st, String step, String title) =>
            {'number': n, 'job': 'job-$n', 'title': title, 'state': st, 'current': {'step': step}};
        body = {
          'id': 'r1',
          'alive': true,
          'started_at': '2026-11-08T21:00:00',
          'status': 'running',
          'issues': [
            it(1, 'done', 'work', '로그인 화면 고치기'),
            it(2, 'running', 'work', '목록 정렬 추가'),
            it(3, 'running', 'design', '설정 화면 설계'),
            it(4, 'blocked', 'review', '저장 오류 원인 찾기'),
            it(5, 'waiting', 'work', '알림 문구 정리'),
          ],
        };
      } else if (p == '/automation/jobs/job-2') {
        body = {'attempts': 2, 'model_sec': 30, 'calls': [{}, {}, {}]};
      } else if (p == '/automation/runs/r1/report') {
        body = {'text': '오늘 보고 내용'};
      } else if (p == '/automation/directions') {
        body = [];
      }
      return http.Response.bytes(utf8.encode(jsonEncode(body)), 200,
          headers: {'content-type': 'application/json'});
    }));
    final ctrl = OfficeController(AutomationController(client));
    final boundaryKey = GlobalKey();
    await tester.pumpWidget(MaterialApp(
      theme: buildTheme(Brightness.dark),
      home: Scaffold(
        body: RepaintBoundary(
          key: boundaryKey,
          child: ColoredBox(color: AppColors.dark.background, child: OfficePage(ctrl: ctrl)),
        ),
      ),
    ));
    await tester.pump(const Duration(milliseconds: 200));
    await tester.pump(const Duration(milliseconds: 200));
    await tester.tap(find.byKey(const Key('office-history-run-0')));
    await tester.pump(const Duration(milliseconds: 100));
    await tester.tap(find.byKey(const Key('office-history-issue-2')));
    await tester.pump(const Duration(milliseconds: 100));
    await tester.pump(const Duration(milliseconds: 100));
    final out = File('test_shots/out/office_layout_b_full.png');
    await tester.runAsync(() async {
      final b = boundaryKey.currentContext!.findRenderObject() as RenderRepaintBoundary;
      final image = await b.toImage(pixelRatio: 1);
      final data = await image.toByteData(format: ui.ImageByteFormat.png);
      out.parent.createSync(recursive: true);
      out.writeAsBytesSync(data!.buffer.asUint8List());
    });
    expect(out.existsSync() && out.lengthSync() > 0, isTrue);
    await expectLater(find.byType(OfficePage), matchesGoldenFile('office_layout_b_full.png'));
  });
}
