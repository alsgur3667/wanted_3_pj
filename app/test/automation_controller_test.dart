import 'dart:async';
import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'package:agent_desktop/api/host_client.dart';
import 'package:agent_desktop/state/automation_controller.dart';

/// 자동화 API 흉내. 시험마다 값을 바꾼다.
class FakeAutomation {
  Map<String, dynamic> summary = {'running': 1, 'waiting': 0, 'latest': 'r1'};
  Map<String, dynamic> run = {
    'id': 'r1',
    'alive': true,
    'status': 'running',
    'issues': [
      {'number': 7, 'job': 'job-7', 'title': '성운', 'state': 'running'},
    ],
  };
  Map<String, Map<String, dynamic>> jobs = {
    'job-7': {'job': 'job-7', 'state': 'running', 'calls': []},
    'job-8': {'job': 'job-8', 'state': 'waiting', 'calls': []},
  };
  List<Map<String, dynamic>> tools = [];
  List<Map<String, dynamic>> problemRows = [];
  final Map<String, Map<String, dynamic>> calls = {};
  bool down = false;
  int status = 200;
  String view = 'a';
  final List<String> asked = [];
  final Map<String, Completer<void>> holds = {};

  late final client = HostClient(client: MockClient(_handle));

  Future<http.Response> _handle(http.Request r) async {
    asked.add(r.url.path + (r.url.hasQuery ? '?${r.url.query}' : ''));
    if (down) throw http.ClientException('끊김');
    final hold = holds[r.url.path];
    if (hold != null) await hold.future;
    if (status != 200) return http.Response('{}', status);
    final path = r.url.path;
    Object? body;
    if (path == '/automation/summary') {
      body = summary;
    } else if (path == '/automation/runs/r1') {
      body = run;
    } else if (path == '/automation/view') {
      if (r.method == 'PUT') view = (jsonDecode(r.body) as Map)['view'] as String;
      body = {'view': view};
    } else if (path.endsWith('/tools')) {
      final after = int.parse(r.url.queryParameters['after'] ?? '0');
      body = {'rows': tools.skip(after).toList(), 'next': tools.length};
    } else if (path.endsWith('/problems')) {
      body = problemRows;
    } else if (path.contains('/calls/')) {
      final parts = path.split('/');
      final found = calls['${parts[3]}/${parts[5]}/${parts[6]}'];
      if (found == null) return http.Response('{}', 404);
      body = found;
    } else if (path.startsWith('/automation/jobs/')) {
      body = jobs[path.split('/').last];
    }
    return http.Response.bytes(utf8.encode(jsonEncode(body)), 200);
  }
}

void main() {
  test('도는 실행이 있으면 짧은 주기다', () async {
    final f = FakeAutomation();
    final c = AutomationController(f.client);
    await c.refresh();
    expect(c.running, 1);
    expect(c.nextDelay, c.fast);
    c.dispose();
  });

  test('끝나면 긴 주기로 바꾼다', () async {
    final f = FakeAutomation()..summary = {'running': 0, 'waiting': 2, 'latest': 'r1'};
    final c = AutomationController(f.client);
    await c.refresh();
    expect(c.waiting, 2);
    expect(c.nextDelay, c.slow);
    c.dispose();
  });

  test('화면을 보고 있지 않으면 요약만 읽는다', () async {
    final f = FakeAutomation();
    final c = AutomationController(f.client);
    await c.refresh();
    expect(f.asked, ['/automation/summary']);
    c.dispose();
  });

  test('화면을 열면 최근 실행과 보기를 읽는다', () async {
    final f = FakeAutomation()..view = 'ab';
    final c = AutomationController(f.client);
    await c.open();
    expect(c.run?['id'], 'r1');
    expect(c.view, 'ab');
    c.close();
    c.dispose();
  });

  test('이슈를 열면 도구를 after 로 이어 받는다', () async {
    final f = FakeAutomation()
      ..tools = [
        {'tool': 'Read'},
        {'tool': 'Edit'},
      ];
    final c = AutomationController(f.client);
    await c.open();
    await c.openJob('job-7');
    expect(c.tools.length, 2);
    f.tools.add({'tool': 'Bash'});
    await c.refresh();
    expect(c.tools.map((e) => e['tool']), ['Read', 'Edit', 'Bash']);
    expect(f.asked.where((e) => e.contains('/tools')).last, contains('after=2'));
    c.close();
    c.dispose();
  });

  test('다른 이슈를 열면 도구를 비운다', () async {
    final f = FakeAutomation()
      ..tools = [
        {'tool': 'Read'},
      ];
    final c = AutomationController(f.client);
    await c.open();
    await c.openJob('job-7');
    f.tools = [];
    await c.openJob('job-8');
    expect(c.tools, isEmpty);
    expect(c.job?['job'], 'job-8');
    c.close();
    c.dispose();
  });

  test('늦게 온 앞 이슈의 답은 버린다', () async {
    final f = FakeAutomation();
    final c = AutomationController(f.client);
    await c.open();
    final hold = Completer<void>();
    f.holds['/automation/jobs/job-7'] = hold;
    final first = c.openJob('job-7');
    await c.openJob('job-8');
    hold.complete();
    await first;
    expect(c.job?['job'], 'job-8');
    c.close();
    c.dispose();
  });

  test('읽기가 실패하면 값을 두고 끊김을 표시한다', () async {
    final f = FakeAutomation();
    final c = AutomationController(f.client);
    await c.open();
    f.down = true;
    await c.refresh();
    expect(c.disconnected, isTrue);
    expect(c.run?['id'], 'r1');
    expect(c.running, 1);
    c.close();
    c.dispose();
  });

  test('다시 연결되면 끊김을 지운다', () async {
    final f = FakeAutomation();
    final c = AutomationController(f.client);
    await c.open();
    f.down = true;
    await c.refresh();
    f.down = false;
    await c.refresh();
    expect(c.disconnected, isFalse);
    c.close();
    c.dispose();
  });

  test('경로가 없으면 쓸 수 없다고 본다', () async {
    final f = FakeAutomation()..status = 404;
    final c = AutomationController(f.client);
    await c.refresh();
    expect(c.available, isFalse);
    expect(c.disconnected, isFalse);
    c.dispose();
  });

  test('토큰을 요구하는 호스트도 쓸 수 없다고 본다', () async {
    final f = FakeAutomation()..status = 401;
    final c = AutomationController(f.client);
    await c.refresh();
    expect(c.available, isFalse);
    c.dispose();
  });

  test('겹쳐 읽지 않는다', () async {
    final f = FakeAutomation();
    final c = AutomationController(f.client);
    final hold = Completer<void>();
    f.holds['/automation/summary'] = hold;
    final a = c.refresh();
    final b = c.refresh();
    hold.complete();
    await Future.wait([a, b]);
    expect(f.asked.where((e) => e == '/automation/summary').length, 1);
    c.dispose();
  });

  test('보기를 바꾸면 호스트에 저장한다', () async {
    final f = FakeAutomation();
    final c = AutomationController(f.client);
    await c.open();
    await c.setView('b');
    expect(c.view, 'b');
    expect(f.view, 'b');
    c.close();
    c.dispose();
  });

  test('이슈를 닫으면 도구를 더 읽지 않는다', () async {
    final f = FakeAutomation();
    final c = AutomationController(f.client);
    await c.open();
    await c.openJob('job-7');
    c.closeJob();
    f.asked.clear();
    await c.refresh();
    expect(f.asked.where((e) => e.contains('/jobs/')), isEmpty);
    expect(c.job, isNull);
    c.close();
    c.dispose();
  });

  test('도구는 최근 줄만 메모리에 둔다', () async {
    final f = FakeAutomation()
      ..tools = [
        for (var i = 0; i < 30; i++) {'tool': 'T$i'},
      ];
    final c = AutomationController(f.client, keepTools: 10);
    await c.open();
    await c.openJob('job-7');
    expect(c.tools.length, 10);
    expect(c.tools.first['tool'], 'T20');
    c.close();
    c.dispose();
  });

  test('dispose 뒤에는 알리지 않는다', () async {
    final f = FakeAutomation();
    final c = AutomationController(f.client);
    final hold = Completer<void>();
    f.holds['/automation/summary'] = hold;
    final a = c.refresh();
    c.dispose();
    hold.complete();
    await a;
  });
}
