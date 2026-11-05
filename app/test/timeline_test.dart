import 'package:agent_desktop/api/events.dart';
import 'package:agent_desktop/state/timeline.dart';
import 'package:flutter_test/flutter_test.dart';

HostEvent ev(String type, Map<String, dynamic> json) => HostEvent.fromSse(type, json);

void main() {
  test('텍스트 델타는 같은 말풍선에 이어 붙는다', () {
    final t = Timeline()..addUser('안녕');
    t.apply(ev('text_delta', {'text': '안녕'}));
    t.apply(ev('text_delta', {'text': '하세요'}));
    expect(t.items.length, 2);
    expect((t.items.last as AssistantMessage).text, '안녕하세요');
  });

  test('도구 카드 뒤의 글자는 새 말풍선이 된다', () {
    final t = Timeline();
    t.apply(ev('text_delta', {'text': '찾아볼게요'}));
    t.apply(ev('tool_call', {'call_id': 'c1', 'agent': 'fileflow', 'tool': 'find_files', 'args': {}}));
    t.apply(ev('text_delta', {'text': '찾았어요'}));
    expect(t.items.map((i) => i.runtimeType).toList(), [AssistantMessage, ToolCard, AssistantMessage]);
  });

  test('tool_result가 같은 callId의 카드를 갱신한다', () {
    final t = Timeline();
    t.apply(ev('tool_call', {'call_id': 'c1', 'agent': 'fileflow', 'tool': 'find_files', 'args': {'query': 'a'}}));
    expect((t.items.single as ToolCard).status, ToolStatus.running);
    t.apply(ev('tool_result', {
      'call_id': 'c1', 'ok': true, 'summary': '3개 찾음', 'denied': false,
      'table': {'columns': ['이름'], 'rows': [['a.pdf']]},
    }));
    final card = t.items.single as ToolCard;
    expect(card.status, ToolStatus.ok);
    expect(card.summary, '3개 찾음');
    expect(card.table!.rows, [['a.pdf']]);
  });

  test('승인 대기 중에는 waitingApproval이 true', () {
    final t = Timeline();
    t.apply(ev('tool_call', {'call_id': 'c1', 'agent': 'fileflow', 'tool': 'apply_plan', 'args': {}}));
    t.apply(ev('approval_request', {'approval_id': 'a1', 'call_id': 'c1', 'summary': '3개 이동', 'table': null}));
    expect(t.waitingApproval, isTrue);
    t.apply(ev('tool_result', {'call_id': 'c1', 'ok': true, 'summary': '옮김 3개', 'denied': false}));
    expect(t.waitingApproval, isFalse);
  });

  test('거절 결과는 denied로 표시', () {
    final t = Timeline();
    t.apply(ev('tool_call', {'call_id': 'c1', 'agent': 'fileflow', 'tool': 'apply_plan', 'args': {}}));
    t.apply(ev('approval_request', {'approval_id': 'a1', 'call_id': 'c1', 'summary': 's', 'table': null}));
    t.markDecided('a1', false);
    t.apply(ev('tool_result', {'call_id': 'c1', 'ok': false, 'summary': '사용자가 거절함', 'denied': true}));
    expect(t.items.whereType<ToolCard>().single.status, ToolStatus.denied);
    expect(t.items.whereType<ApprovalCard>().single.decided, isFalse);
  });

  test('설정 필요와 오류 이벤트도 아이템이 된다', () {
    final t = Timeline();
    t.apply(ev('settings_required', {'agent': 'fileflow', 'missing': ['roots']}));
    t.apply(ev('error', {'message': '잠시 안 됨', 'retryable': true}));
    expect((t.items[0] as SettingsCard).missing, ['roots']);
    expect((t.items[1] as ErrorItem).retryable, isTrue);
  });

  test('기록에서 복원한 타임라인은 도구 카드를 포함한다', () {
    final t = Timeline.fromHistory([
      {'role': 'user', 'content': '찾아줘'},
      {
        'role': 'assistant', 'content': null,
        'tool_calls': [
          {'id': 'c1', 'type': 'function', 'function': {'name': 'fileflow__find_files', 'arguments': '{"query":"a"}'}}
        ],
      },
      {'role': 'tool', 'tool_call_id': 'c1', 'content': '{"ok":true,"summary":"1개 찾음","table":null,"error":null,"denied":false}'},
      {'role': 'assistant', 'content': '찾았어요'},
    ]);
    expect(t.items.map((i) => i.runtimeType).toList(), [UserMessage, ToolCard, AssistantMessage]);
    final card = t.items[1] as ToolCard;
    expect(card.agent, 'fileflow');
    expect(card.tool, 'find_files');
    expect(card.status, ToolStatus.ok);
  });

  test('흐름 경로 이벤트와 기록은 어느 단계로 처리했는지 보여 주는 줄이 된다', () {
    final t = Timeline();
    t.apply(ev('route', {'intent': 'request', 'node': 'request', 'reason': '금액 오류'}));
    t.apply(ev('text_delta', {'text': '확인할게요'}));
    expect((t.items[0] as RouteItem).node, 'request');
    expect(t.items[1], isA<AssistantMessage>());

    final h = Timeline.fromHistory([
      {'role': 'user', 'content': '쿠폰 이상해요'},
      {'role': 'route', 'intent': 'request', 'node': 'request', 'reason': 'r', 'asked': ['device']},
      {'role': 'assistant', 'content': '기기를 알려 주세요'},
    ]);
    expect(h.items.map((i) => i.runtimeType).toList(), [UserMessage, RouteItem, AssistantMessage]);
  });

  test('단계 이름은 한국어로', () {
    expect(RouteItem('request').label, '요청 정리');
    expect(RouteItem('change').label, '통역');
    expect(RouteItem('없는 단계').label, '없는 단계');
  });

  test('받아쓰기 진행은 한 줄을 고쳐 쓴다', () {
    final e = ev('transcribe_progress', {'done': 2, 'total': 5}) as TranscribeProgress;
    expect((e.done, e.total), (2, 5));
    final t = Timeline();
    t.apply(ev('transcribe_progress', {'done': 1, 'total': 5}));
    t.apply(ev('transcribe_progress', {'done': 2, 'total': 5}));
    expect(t.items.whereType<TranscribeItem>().length, 1);
    expect(t.items.whereType<TranscribeItem>().single.label, '녹취 중 2/5');
  });

  test('회의 정리 단계 이름과 저장된 녹음 표시', () {
    final t = Timeline()..apply(ev('route', {'intent': 'meeting', 'node': 'meeting', 'reason': '녹음 첨부'}));
    expect((t.items.single as RouteItem).label, '회의 정리');
    final h = Timeline.fromHistory([
      {'role': 'user', 'content': '@매니저 회의 정리해 줘', 'audio': {'name': '회의.m4a', 'duration': 65.0}, 'transcript': '[00:00] 가'},
    ]);
    final user = h.items.single as UserMessage;
    expect(user.images.single, {'name': '회의.m4a', 'kind': 'audio'});
  });

  test('처리 기록은 답 아래 한 줄로 남고, 저장된 기록에서도 되살아난다', () {
    final log = {
      'staff': '통역 담당', 'node': 'change', 'label': 'change@3', 'intent': 'change', 'confidence': 0.9,
      'reason': '결정 변경', 'llm_calls': 3, 'prompt_tokens': 2500, 'completion_tokens': 130,
      'tools': ['search_tasks'], 'ms': 4200,
    };
    final t = Timeline();
    t.apply(ev('text_delta', {'text': '정한 이유는 이래요'}));
    t.apply(ev('turn_log', log));
    final item = t.items.last as TurnLogItem;
    expect(item.log.staff, '통역 담당');
    expect(item.log.summary, '통역 담당 · change@3 · 모델 3번 · 토큰 2,500 → 130 · 4.2초');
    expect(item.log.tools, ['search_tasks']);

    final saved = Timeline.fromHistory([{'role': 'turn_log', ...log, 'prompt_tokens': null, 'completion_tokens': null}]);
    expect((saved.items.single as TurnLogItem).log.summary, '통역 담당 · change@3 · 모델 3번 · 토큰 모름 · 4.2초');
  });

  test('승인 요청의 view 는 카드의 layout 이 되고, 없으면 null', () {
    final t = Timeline();
    t.apply(ev('approval_request', {
      'approval_id': 'a1', 'call_id': 'c1', 'summary': 's', 'table': null,
      'view': {'plan_id': 'p1', 'open': 2},
    }));
    t.apply(ev('approval_request', {'approval_id': 'a2', 'call_id': 'c2', 'summary': 's', 'table': null, 'view': null}));
    final cards = t.items.whereType<ApprovalCard>().toList();
    expect(cards.first.layout, {'plan_id': 'p1', 'open': 2});
    expect(cards.last.layout, isNull);
  });
}
