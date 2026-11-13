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

  /// 도구 한 번에 줄 줄 수. 없으면 전부
  int? toolPage;
  Duration readTimeout = const Duration(seconds: 15);

  // 끝난 뒤 · 기록 탭 · 오판(11/08)
  Map<String, dynamic> history = {'repos': [], 'rows': [], 'problems': [], 'roles': [], 'totals': {}};
  final Map<String, Map<String, dynamic>> runs = {};
  final Map<String, Map<String, dynamic>> reviews = {};
  final Map<String, Map<String, dynamic>> prs = {};
  final Map<String, String> reports = {};
  final Map<String, Map<String, dynamic>> shots = {};
  final Map<String, List<int>> shotBytes = {};
  // 사람 판단(11/09)
  final Map<String, Map<String, dynamic>> judges = {};
  final Map<String, List<int>> imageBytes = {};
  Map<String, dynamic>? direction;
  final List<Map<String, dynamic>> posted = [];
  int postStatus = 200;
  String postDetail = '';
  Map<String, dynamic> postReply = {};
  // 자동화 홈 · 이슈 맡기기(11/11)
  Map<String, dynamic> homeData = {'todo': [], 'running': [], 'queue': [], 'recent': []};
  List<Map<String, dynamic>> issueRows = [];

  /// 저장소별 이슈 목록 오류(호스트가 502 와 detail 로 돌려준다, 11/12)
  final Map<String, String> issuesError = {};
  /// 이슈 미리보기 답(issues/<번호>). 없으면 502(11/11)
  final Map<int, Map<String, dynamic>> issuePreviews = {};
  Map<String, dynamic> options = {
    'repos': [
      {'path': 'C:/repo', 'slug': 'me/repo'},
    ],
    'bundles': {
      '권장': {'designer': 'opus', 'worker': 'sonnet'},
      '아끼기': {'designer': 'sonnet', 'worker': 'haiku'},
    },
  };

  late final client = HostClient(client: MockClient(_handle), readTimeout: readTimeout);

  http.Response _reply(Object? body, [int code = 200]) => http.Response.bytes(utf8.encode(jsonEncode(body)), code);

  Future<http.Response> _handle(http.Request r) async {
    asked.add(r.url.path + (r.url.hasQuery ? '?${r.url.query}' : ''));
    if (down) throw http.ClientException('끊김');
    final hold = holds[r.url.path];
    if (hold != null) await hold.future;
    if (status != 200) return http.Response('{}', status);
    final path = r.url.path;
    if (path.contains('/images/')) {
      final parts = path.split('/');     // /automation/jobs/<job>/images/<kind>/<이름>
      final bytes = imageBytes['${parts[3]}/${parts[5]}/${Uri.decodeComponent(parts[6])}'];
      return bytes == null ? http.Response('{}', 404) : http.Response.bytes(bytes, 200, headers: {'content-type': 'image/png'});
    }
    if (path == '/automation/directions') return _reply(direction == null ? [] : [{'id': direction!['id']}]);
    if (path.startsWith('/automation/directions/') && direction != null) return _reply(direction);
    if (r.method == 'GET' && path.endsWith('/judge')) {
      final found = judges[path.split('/')[3]];
      return found == null ? _reply({'detail': '기록이 없다'}, 404) : _reply(found);
    }
    if (r.method == 'POST' && (path.endsWith('/merge') || path.endsWith('/retry') || path.endsWith('/misjudged') || path.endsWith('/judge'))) {
      posted.add({'path': path, 'body': jsonDecode(r.body)});
      if (postStatus != 200) return _reply({'detail': postDetail}, postStatus);
      if (path.endsWith('/misjudged')) {
        final n = int.parse(path.split('/')[5]);
        problemRows[n] = {...problemRows[n], 'misjudged': true, 'misjudged_note': (jsonDecode(r.body) as Map)['note']};
        return _reply(problemRows[n]);
      }
      return _reply(postReply);
    }
    if (path == '/automation/history') return _reply(history);
    if (path.contains('/shots/')) {
      final parts = path.split('/');     // /automation/jobs/<job>/shots/<시도>[/<이름>]
      if (parts.length == 7) {
        final bytes = shotBytes['${parts[3]}/${parts[5]}/${parts[6]}'];
        return bytes == null ? http.Response('{}', 404) : http.Response.bytes(bytes, 200, headers: {'content-type': 'image/png'});
      }
      return _reply(shots['${parts[3]}/${parts[5]}'] ?? {'attempt': int.parse(parts[5]), 'files': [], 'verdict': null});
    }
    if (path.startsWith('/automation/runs/') && path.endsWith('/report')) {
      final text = reports[path.split('/')[3]];
      return text == null ? _reply({'detail': '기록이 없다'}, 404) : _reply({'text': text});
    }
    if (path.endsWith('/review') || path.endsWith('/pr')) {
      final id = path.split('/')[3];
      final found = path.endsWith('/review') ? reviews[id] : prs[id];
      return found == null ? _reply({'detail': 'PR 상태를 읽지 못했다'}, path.endsWith('/pr') ? 502 : 404) : _reply(found);
    }
    if (path == '/automation/home') return _reply(homeData);
    if (path == '/automation/options') return _reply(options);
    if (path == '/automation/issues' && r.method == 'GET') {
      final repo = r.url.queryParameters['repo'];
      final err = issuesError[repo];
      return err == null ? _reply(issueRows) : _reply({'detail': err}, 502);
    }
    if (path.startsWith('/automation/issues/') && r.method == 'GET') {
      final n = int.parse(path.substring('/automation/issues/'.length));
      final got = issuePreviews[n];
      return got == null ? _reply({'detail': 'no issue $n'}, 502) : _reply(got);
    }
    if ((path == '/automation/issues' || path == '/automation/assign') && r.method == 'POST') {
      posted.add({'path': path, 'body': jsonDecode(r.body)});
      if (postStatus != 200) return _reply({'detail': postDetail}, postStatus);
      return _reply(postReply);
    }
    if ((path == '/automation/queues/release' || path == '/automation/queues/discard' || path == '/automation/pause-all') && r.method == 'POST') {
      posted.add({'path': path, 'body': jsonDecode(r.body)});
      if (postStatus != 200) return _reply({'detail': postDetail}, postStatus);
      return _reply(path.endsWith('discard') ? {'held': []} : path.endsWith('release') ? {'started': true} : {'paused': []});
    }
    if (path.startsWith('/automation/queue/') && r.method == 'DELETE') {
      posted.add({'path': path, 'method': 'DELETE'});
      return _reply({'id': path.split('/').last});
    }
    Object? body;
    if (path == '/automation/summary') {
      body = summary;
    } else if (path.startsWith('/automation/runs/') && path.split('/').length == 4 && path != '/automation/runs/r1') {
      final found = runs[path.split('/').last];
      if (found == null) return http.Response('{}', 404);
      body = found;
    } else if (path == '/automation/runs/r1') {
      body = run;
    } else if (path == '/automation/view') {
      if (r.method == 'PUT') view = (jsonDecode(r.body) as Map)['view'] as String;
      body = {'view': view};
    } else if (path.endsWith('/tools')) {
      final after = int.parse(r.url.queryParameters['after'] ?? '0');
      final rows = tools.skip(after).take(toolPage ?? tools.length).toList();
      body = {'rows': rows, 'next': after + rows.length, 'more': after + rows.length < tools.length};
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
  group('자동화 홈 · 이슈 맡기기(11/11)', () {
    test('화면을 열면 홈을 읽는다', () async {
      final f = FakeAutomation()..homeData = {'todo': [{'kind': 'merge'}], 'running': [], 'queue': [], 'recent': []};
      final c = AutomationController(f.client);
      await c.open();
      expect(c.home?['todo'], hasLength(1));
      expect(c.todoCount, 1);
    });

    test('화면을 보고 있지 않으면 홈을 읽지 않는다', () async {
      final f = FakeAutomation();
      final c = AutomationController(f.client);
      await c.refresh();
      expect(f.asked.where((a) => a == '/automation/home'), isEmpty);
    });

    test('맡기면 고른 값을 보내고 홈을 다시 읽는다', () async {
      final f = FakeAutomation()..postReply = {'started': false, 'entry': 'e1', 'ahead': []};
      final c = AutomationController(f.client);
      await c.open();
      final before = f.asked.where((a) => a == '/automation/home').length;
      final got = await c.assign('C:/repo', [68, 69], {'worker': 'sonnet'}, 2);
      expect(got['entry'], 'e1');
      expect(f.posted.last, {'path': '/automation/assign', 'body': {'repo': 'C:/repo', 'issues': [68, 69], 'models': {'worker': 'sonnet'}, 'parallel': 2}});
      expect(f.asked.where((a) => a == '/automation/home').length, before + 1);
    });

    test('이슈 목록과 새 이슈', () async {
      final f = FakeAutomation()
        ..issueRows = [{'number': 68, 'title': '가', 'tags': []}]
        ..postReply = {'number': 71, 'title': '나'};
      final c = AutomationController(f.client);
      expect((await c.issuesOf('C:/repo')).single['number'], 68);
      expect(f.asked.last, '/automation/issues?repo=C%3A%2Frepo');
      expect((await c.createIssue('C:/repo', '나', '본문'))['number'], 71);
      expect(f.posted.last['body'], {'repo': 'C:/repo', 'title': '나', 'body': '본문'});
    });

    test('홈에서 고른 방향을 최근 방향 대신 읽는다', () async {
      final f = FakeAutomation()..direction = {'id': 'd9', 'status': 'waiting'};
      final c = AutomationController(f.client);
      await c.open();
      await c.showDirection('d9');
      expect(f.asked.last, '/automation/directions/d9');
      await c.refresh();
      expect(f.asked.where((a) => a.startsWith('/automation/directions')).last, '/automation/directions/d9');
    });

    test('읽는 중에 맡겨도 맡긴 뒤의 홈을 다시 읽는다(11/11 사용자 확인 1)', () async {
      final f = FakeAutomation()..postReply = {'started': false, 'entry': 'e1', 'ahead': []};
      final c = AutomationController(f.client);
      await c.open();
      final hold = Completer<void>();
      f.holds['/automation/runs/r1'] = hold; // 주기 읽기가 홈을 이미 읽고 실행을 읽는 중이다
      final ticking = c.refresh();
      await Future<void>.delayed(Duration.zero);
      f.homeData = {'todo': [], 'running': [], 'queue': [{'entry': 'e1', 'state': 'waiting'}], 'recent': []};
      final assigning = c.assign('C:/repo', [69], {}, 1);
      await Future<void>.delayed(Duration.zero);
      hold.complete();
      await Future.wait([ticking, assigning]);
      expect(c.home?['queue'], hasLength(1), reason: '맡긴 뒤 홈에 새 대기 항목이 보인다');
    });

    test('방향을 결정하면 홈을 다시 읽는다', () async {
      final f = FakeAutomation()..direction = {'id': 'd1', 'status': 'waiting'};
      final c = AutomationController(f.client);
      await c.open();
      await c.showDirection('d1');
      final before = f.asked.where((a) => a == '/automation/home').length;
      await c.replan('더 잘게');
      expect(f.asked.where((a) => a == '/automation/home').length, before + 1);
    });

    test('포기한 작업을 판단하면 홈을 다시 읽는다', () async {
      final f = FakeAutomation();
      final c = AutomationController(f.client);
      await c.open();
      final before = f.asked.where((a) => a == '/automation/home').length;
      await c.judgeDecide('job-8', 'drop');
      expect(f.asked.where((a) => a == '/automation/home').length, before + 1);
    });

    test('대기열에서 빼면 저장소 이름을 바꿔 부른다', () async {
      final f = FakeAutomation();
      final c = AutomationController(f.client);
      await c.removeQueued('me/repo', 'e1');
      expect(f.posted.last, {'path': '/automation/queue/me--repo/e1', 'method': 'DELETE'});
    });
  });

  test('호스트가 답을 안 하면 끊김을 보이고 다음 읽기가 돈다', () async {
    final f = FakeAutomation()
      ..readTimeout = const Duration(milliseconds: 30)
      ..holds['/automation/summary'] = Completer<void>();
    final c = AutomationController(f.client);
    await c.refresh().timeout(const Duration(seconds: 5));
    expect(c.disconnected, isTrue);
    f.holds.clear();
    await c.refresh();
    expect(c.disconnected, isFalse);
    c.dispose();
  });

  test('끝난 작업의 도구는 쪽이 남아 있으면 이어서 다 받는다', () async {
    final f = FakeAutomation()
      ..tools = [for (var i = 0; i < 25; i++) {'id': 't$i', 'event': 'start'}]
      ..toolPage = 10;
    final c = AutomationController(f.client);
    await c.openJob('job-7');
    expect(c.tools.length, 25);
    c.dispose();
  });

  test('읽는 중에 이슈를 열어도 도구가 두 번 쌓이지 않는다', () async {
    final f = FakeAutomation()..tools = [{'id': 't0', 'event': 'start'}, {'id': 't1', 'event': 'start'}];
    final c = AutomationController(f.client);
    await c.open();
    await Future.wait([c.refresh(), c.openJob('job-7')]);
    expect(c.tools.map((e) => e['id']).toList(), ['t0', 't1']);
    c.dispose();
  });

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

  test('겹쳐 읽지 않고, 읽는 중에 온 요청은 하나로 모아 끝난 뒤 한 번 더 읽는다', () async {
    final f = FakeAutomation();
    final c = AutomationController(f.client);
    final hold = Completer<void>();
    f.holds['/automation/summary'] = hold;
    final a = c.refresh();
    final b = c.refresh();
    final d = c.refresh();
    await Future<void>.delayed(Duration.zero);
    expect(f.asked.where((e) => e == '/automation/summary').length, 1, reason: '읽는 동안은 새로 읽지 않는다');
    hold.complete();
    await Future.wait([a, b, d]);
    expect(f.asked.where((e) => e == '/automation/summary').length, 2);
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
