import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:agent_desktop/api/events.dart';
import 'package:agent_desktop/api/host_client.dart';
import 'package:agent_desktop/state/chat_controller.dart';
import 'package:agent_desktop/state/timeline.dart';
import 'package:agent_desktop/ui/chat_view.dart';
import 'package:agent_desktop/ui/theme.dart';

import 'chat_controller_test.dart' show FakeHost;

/// 처리 기록 보기(10/29 시연용): 설정을 켜면 답 아래에 한 줄, 누르면 분류 · 도구가 펼쳐진다
void main() {
  Future<ChatController> pump(WidgetTester tester, {required bool on}) async {
    tester.view.physicalSize = const Size(1200, 800);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final ctrl = ChatController(HostClient(client: FakeHost().client), pollEvery: null)
      ..turnLogOn = on
      ..timeline = (Timeline()
        ..addUser('쿠폰 버그 언제 고쳐져요?')
        ..apply(const TextDelta('아직 끝나지 않았어요'))
        ..apply(HostEvent.fromSse('turn_log', {
          'staff': '보고 담당', 'node': 'status', 'label': 'status@4', 'intent': 'status', 'confidence': 0.95,
          'reason': '진행 질문', 'llm_calls': 6, 'prompt_tokens': 7146, 'completion_tokens': 258,
          'tools': ['이슈 찾기', '이슈 목록 보기'], 'ms': 4531,
          'steps': [
            {'what': '의도 분류', 'prompt_tokens': 900, 'completion_tokens': 40, 'tools': [], 'ms': 600},
            {'what': '지시문 받고 첫 답', 'prompt_tokens': 2000, 'completion_tokens': 30, 'tools': ['이슈 찾기'], 'ms': 700},
            {'what': '도구 결과 읽고 답', 'prompt_tokens': 4246, 'completion_tokens': 188, 'tools': [], 'ms': 2100},
          ],
        })));
    await tester.pumpWidget(MaterialApp(
      theme: buildTheme(Brightness.light),
      home: Scaffold(body: ChatView(controller: ctrl, onOpenSettings: () {})),
    ));
    await tester.pumpAndSettle();
    return ctrl;
  }

  const line = '처리 기록 · 보고 담당 · status@4 · 모델 6번 · 토큰 7,146 → 258 · 4.5초';

  testWidgets('설정을 켜면 답 아래 처리 기록 한 줄이 보이고, 누르면 분류 · 도구가 펼쳐진다', (tester) async {
    await pump(tester, on: true);
    expect(find.text(line), findsOneWidget);
    await tester.tap(find.text(line));
    await tester.pumpAndSettle();
    expect(find.textContaining('분류: status (확신도 0.95) — 진행 질문'), findsOneWidget);
    expect(find.textContaining('부른 도구: 이슈 찾기, 이슈 목록 보기'), findsOneWidget);
    expect(find.textContaining('1. 의도 분류 · 토큰 900 → 40 · 0.6초'), findsOneWidget);
    expect(find.textContaining('2. 지시문 받고 첫 답 · 토큰 2,000 → 30 · 0.7초 · 도구 요청: 이슈 찾기'), findsOneWidget);
    expect(find.textContaining('3. 도구 결과 읽고 답 · 토큰 4,246 → 188 · 2.1초'), findsOneWidget);
  });

  testWidgets('설정을 끄면 처리 기록이 보이지 않는다', (tester) async {
    await pump(tester, on: false);
    expect(find.text(line), findsNothing);
  });
}
