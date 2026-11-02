// 답 멈추기(11/02 시연: 서버 모델이 같은 말을 122초 되풀이했는데 앱에 멈출 단추가 없었다)
import 'dart:async';
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;

import 'package:agent_desktop/api/host_client.dart';
import 'package:agent_desktop/state/chat_controller.dart';
import 'package:agent_desktop/state/timeline.dart';
import 'package:agent_desktop/ui/composer.dart';
import 'package:agent_desktop/ui/theme.dart';

import 'chat_controller_test.dart' show FakeHost;

/// 메시지 보내기만 끝나지 않는 답(글 조각 하나 뒤 멈춤)으로 바꾸고, 나머지는 FakeHost 에 맡긴다
class HangingClient extends http.BaseClient {
  HangingClient(this.inner);

  final http.Client inner;
  final answer = StreamController<List<int>>();
  bool cancelled = false;

  @override
  Future<http.StreamedResponse> send(http.BaseRequest request) async {
    if (request.method == 'POST' && request.url.path.endsWith('/messages')) {
      answer.onCancel = () => cancelled = true;
      answer.add(utf8.encode('event: text_delta\ndata: {"type": "text_delta", "text": "📌 결론 "}\n\n'));
      return http.StreamedResponse(answer.stream, 200, headers: {'content-type': 'text/event-stream'});
    }
    return inner.send(request);
  }
}

void main() {
  test('답을 받는 중에 멈추면 연결을 끊고 멈췄다고 남긴다', () async {
    final hanging = HangingClient(FakeHost().client);
    final ctrl = ChatController(HostClient(client: hanging), pollEvery: null);
    await ctrl.checkHost();
    await ctrl.chooseAccount('jisoo');
    await ctrl.open('c1');
    final sending = ctrl.send('왜 하루 더 걸려요?');
    await Future<void>.delayed(const Duration(milliseconds: 50));
    expect(ctrl.busy, isTrue);
    await ctrl.stopSending();
    await sending;
    expect(hanging.cancelled, isTrue); // 호스트 → 게이트웨이 → vLLM 생성도 멈춘다
    expect(ctrl.busy, isFalse);
    expect(ctrl.timeline.items.whereType<ErrorItem>().last.message, '답을 멈췄어요');
  });

  test('보내는 중이 아니면 멈추기는 아무 일도 하지 않는다', () async {
    final ctrl = ChatController(HostClient(client: FakeHost().client), pollEvery: null);
    await ctrl.stopSending();
    expect(ctrl.busy, isFalse);
  });

  testWidgets('답을 받는 중이면 보내기 단추가 멈추기 단추로 바뀐다', (tester) async {
    var stopped = 0;
    Widget composer(bool busy) => MaterialApp(
          theme: buildTheme(Brightness.light),
          home: Scaffold(
            body: Composer(enabled: !busy, hint: '부탁하기', onSend: (_) {}, busy: busy, onStop: () => stopped++),
          ),
        );
    await tester.pumpWidget(composer(false));
    expect(find.byTooltip('답 멈추기'), findsNothing);
    await tester.pumpWidget(composer(true));
    await tester.tap(find.byTooltip('답 멈추기'));
    expect(stopped, 1);
  });
}
