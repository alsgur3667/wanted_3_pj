import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:agent_desktop/api/host_client.dart';
import 'package:agent_desktop/state/chat_controller.dart';
import 'package:agent_desktop/state/timeline.dart';
import 'package:agent_desktop/ui/settings_page.dart';
import 'package:agent_desktop/ui/theme.dart';

import 'chat_controller_test.dart' show FakeHost;

/// 주소 둘(계획 13b): 팀 기능은 팀 서버 호스트, 파일 정리 · 내 대화는 내 PC 호스트.
Future<(ChatController, FakeHost, FakeHost)> split() async {
  final team = FakeHost(), local = FakeHost();
  final ctrl = ChatController(HostClient(baseUrl: 'http://127.0.0.1:8766', client: team.client),
      local: HostClient(client: local.client), pollEvery: null);
  await ctrl.checkHost();
  expect(await ctrl.login('jisoo', 'demo1234'), isNull);
  return (ctrl, team, local);
}

void main() {
  group('로컬로 사용하기(11/09)', () {
    test('팀 서버가 꺼져 있어도 로그인 없이 내 PC 호스트로 들어간다', () async {
      final team = FakeHost()..healthy = false;
      final local = FakeHost();
      final ctrl = ChatController(HostClient(baseUrl: 'http://127.0.0.1:8766', client: team.client),
          local: HostClient(client: local.client), pollEvery: null);
      await ctrl.checkHost();
      expect(ctrl.teamOnline, isFalse);
      expect(ctrl.localOnline, isTrue);
      expect(await ctrl.useLocal(), isNull);
      expect(ctrl.localMode, isTrue);
      expect(ctrl.meId, 'local');
      expect(identical(ctrl.client, ctrl.local), isTrue); // 팀 기능도 내 PC 호스트로 부른다
      expect(ctrl.connected, isTrue);
      expect(local.calls, contains('POST /accounts/local'));
      expect(team.calls, isNot(contains('POST /login')));
    });

    test('로컬로 쓰다 로그아웃하면 다시 팀 서버를 쓴다', () async {
      final team = FakeHost(), local = FakeHost();
      final teamClient = HostClient(baseUrl: 'http://127.0.0.1:8766', client: team.client);
      final ctrl = ChatController(teamClient, local: HostClient(client: local.client), pollEvery: null);
      await ctrl.checkHost();
      expect(ctrl.teamOnline, isTrue);
      await ctrl.useLocal();
      ctrl.signOut();
      expect(ctrl.localMode, isFalse);
      expect(identical(ctrl.client, teamClient), isTrue);
      expect(ctrl.split, isTrue);
    });

    test('팀 서버를 따로 주지 않은 앱도 로컬로 들어갈 수 있다', () async {
      final host = FakeHost();
      final ctrl = ChatController(HostClient(client: host.client), pollEvery: null);
      await ctrl.checkHost();
      expect(ctrl.teamOnline, isNull); // 팀 서버 설정 없음
      expect(await ctrl.useLocal(), isNull);
      expect(ctrl.meId, 'local');
    });
  });

  test('주소를 하나만 주면 지금처럼 한 호스트를 쓴다', () {
    final ctrl = ChatController(HostClient(client: FakeHost().client), pollEvery: null);
    expect(identical(ctrl.local, ctrl.client), isTrue);
    expect(ctrl.split, isFalse);
  });

  test('로그인 · 프로젝트 · 채널은 팀 서버, 내 대화 · 직원 목록은 내 PC', () async {
    final (ctrl, team, local) = await split();
    expect(ctrl.split, isTrue);
    expect(team.calls, containsAll(['POST /login', 'GET /projects', 'GET /recent']));
    expect(local.calls, containsAll(['GET /agents', 'GET /conversations']));
    expect(local.calls, isNot(contains('POST /login')));
    expect(ctrl.local.account, 'jisoo'); // 내 PC 호스트도 같은 사람으로 부른다(토큰은 팀 서버에만)
    expect(ctrl.local.token, isNull);

    team.calls.clear();
    local.calls.clear();
    await ctrl.newPersonal();
    await ctrl.send('정리해 줘');
    expect(local.calls, containsAll(['POST /conversations', 'POST /conversations/m1/messages']));
    expect(team.calls.where((c) => c.contains('/conversations')), isEmpty);
  });

  test('팀 채널에 이미지를 붙이면 내 PC 가 읽고, 앱이 내용을 팀 서버에 올려 id 로 보낸다', () async {
    final (ctrl, team, local) = await split();
    await ctrl.open('c1', inProject: 'p1');
    await ctrl.attachImages();
    expect(local.calls, contains('POST /pick'));
    await ctrl.send('이거 봐 주세요');
    expect(local.calls, containsAll(['POST /attachments/prepare', 'GET /uploads/loc1.png']));
    final upload = team.bodies.firstWhere((b) => b.containsKey('data'));
    expect(upload['name'], '오류 화면.png');
    expect(upload['text'], '오류 500');
    final message = team.bodies.lastWhere((b) => b.containsKey('text') && b.containsKey('preset_id'));
    expect(message['image_ids'], ['srv1.png']);
    expect(message['images'], isEmpty); // 경로는 팀 서버로 보내지 않는다
    expect(ctrl.uploadUrl('srv1.png'), 'http://127.0.0.1:8766/uploads/srv1.png');
  });

  test('팀 채팅에 녹음을 붙이면 내 PC 가 복사하고, 앱이 팀 서버에 올려 audio_ids 로 보낸다', () async {
    final (ctrl, team, local) = await split();
    await ctrl.open('t1', inProject: 'p1');
    await ctrl.attachAudio();
    expect(ctrl.pendingAudio, endsWith('회의1.m4a'));
    await ctrl.send('@매니저 회의 정리해 줘');
    expect(local.calls, containsAll(['POST /attachments/prepare', 'GET /uploads/loc1.png']));
    final message = team.bodies.lastWhere((b) => b.containsKey('text') && b.containsKey('preset_id'));
    expect(message['audio_ids'], ['srv1.png']);
    expect(message['text'], '@매니저 회의 정리해 줘');
    expect(ctrl.pendingAudio, isNull);
    expect(local.calls, contains('DELETE /uploads/loc1.png')); // 올린 뒤 내 PC 복사본을 지운다
  });

  test('녹음 보내기가 거절되면 호스트 안내를 그대로 보이고 다시 보내기를 띄우지 않는다', () async {
    final (ctrl, team, _) = await split();
    await ctrl.open('t1', inProject: 'p1');
    team.rejectMessage = '녹음은 @매니저 와 함께 보낸다(예: @매니저 회의 정리해 줘)';
    await ctrl.attachAudio();
    await ctrl.send('회의 녹음이에요');
    final error = ctrl.timeline.items.whereType<ErrorItem>().last;
    expect(error.message, contains('녹음은 @매니저 와 함께 보낸다'));
    expect(error.retryable, isFalse);
  });

  test('받아쓰기 서버가 꺼져 다시 보내면 녹음도 다시 올린다', () async {
    final (ctrl, team, _) = await split();
    await ctrl.open('t1', inProject: 'p1');
    team.sseError = '받아쓰기 서버가 꺼져 있어요. 켠 뒤 다시 보내 주세요';
    await ctrl.attachAudio();
    await ctrl.send('@매니저 회의 정리해 줘');
    team.sseError = null;
    await ctrl.retryLast();
    final sent = team.bodies.where((b) => b.containsKey('preset_id')).toList();
    expect(sent.length, 2);
    expect(sent.last['audio_ids'], isNotEmpty);
    expect(sent.last['text'], '@매니저 회의 정리해 줘');
  });

  test('녹음은 하나만: 다시 고르면 앞의 것을 바꾸고, 글이 없으면 (녹음 첨부)로 보낸다', () async {
    final (ctrl, team, _) = await split();
    await ctrl.open('t1', inProject: 'p1');
    await ctrl.attachAudio();
    await ctrl.attachAudio();
    expect(ctrl.pendingAudio, endsWith('회의2.m4a'));
    await ctrl.send('');
    final message = team.bodies.lastWhere((b) => b.containsKey('text') && b.containsKey('preset_id'));
    expect(message['text'], '(녹음 첨부)');
  });

  test('로그인하면 정리 요약을 팀 서버에 올리고, 끄면 올리지 않는다', () async {
    final (ctrl, team, local) = await split();
    await ctrl.sendLocalSummary();
    expect(team.calls, contains('POST /reports/local-summary'));
    expect(team.bodies.last['turns'], 2);

    await ctrl.setLocalSummary(false);
    expect(ctrl.localSummaryOn, isFalse);
    team.calls.clear();
    await ctrl.sendLocalSummary();
    expect(team.calls, isNot(contains('POST /reports/local-summary')));
  });

  testWidgets('설정 화면에서 정리 요약 보내기를 끈다(주소가 둘일 때만 보인다)', (tester) async {
    tester.view.physicalSize = const Size(1400, 900);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final (ctrl, _, local) = await tester.runAsync(split) ?? (throw StateError('split'));
    await tester.pumpWidget(MaterialApp(
      theme: buildTheme(Brightness.light),
      home: SettingsPage(client: ctrl.local, presetId: 'non_dev', ctrl: ctrl),
    ));
    await tester.pumpAndSettle();
    expect(find.text('정리 요약 보내기'), findsOneWidget);
    await tester.ensureVisible(find.text('정리 요약 보내기'));     // 맨 위 «의견 보내기»(11/16) 때문에 아래로 밀렸다
    await tester.pumpAndSettle();
    await tester.runAsync(() async {
      await tester.tap(find.text('정리 요약 보내기'));
      await Future<void>.delayed(const Duration(milliseconds: 50));
    });
    await tester.pumpAndSettle();
    expect(local.summaryOn, isFalse);
    expect(ctrl.localSummaryOn, isFalse);
  });
}
