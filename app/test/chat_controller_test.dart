import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'package:agent_desktop/api/host_client.dart';
import 'package:agent_desktop/state/chat_controller.dart';
import 'package:agent_desktop/state/timeline.dart';

http.Response json(Object body, [int status = 200]) => http.Response.bytes(
    utf8.encode(jsonEncode(body)), status, headers: {'content-type': 'application/json; charset=utf-8'});

Map<String, dynamic> channel(String id, String name) => {'id': id, 'name': name, 'kind': 'manager', 'builtin': true};

/// 가짜 호스트: 계정 세 명, 프로젝트 두 개. 받은 요청의 계정 헤더와 보낸 메시지를 기록한다.
class FakeHost {
  final accounts = [
    {'id': 'jisoo', 'name': '지수', 'role': 'non_dev', 'title': '기획'},
    {'id': 'hyunwoo', 'name': '현우', 'role': 'dev', 'title': '개발'},
    {'id': 'seoyeon', 'name': '서연', 'role': 'non_dev', 'title': '디자인'},
  ];
  late final List<Map<String, dynamic>> projects = [
    {
      'id': 'p1', 'name': '쇼핑앱', 'tracker': 'github', 'target': '', 'guide': '',
      'members': [accounts[0], accounts[1]],
      'channels': [channel('c1', '요청'), channel('c2', '개발'), channel('c3', '진행')],
      'team_chat_id': 't1',
    },
    {
      'id': 'p2', 'name': '사내 예약 시스템', 'tracker': 'notion', 'target': '', 'guide': '',
      'members': [accounts[1]],
      'channels': [channel('c9', '요청')],
      'team_chat_id': 't2',
    },
  ];
  final Map<String, List<Map<String, dynamic>>> messages = {
    'c1': [
      {'role': 'user', 'content': '버튼이 안 눌려요', 'author': 'jisoo'},
    ],
  };
  final List<String?> accountHeaders = [];
  final List<Map<String, dynamic>> saved = [];

  http.Client get client => MockClient((req) async {
        final path = req.url.path;
        final who = req.headers['X-Agency-Account'];
        accountHeaders.add(who);
        if (path == '/health') return json({'ok': true});
        if (path == '/presets') {
          return json([
            {'id': 'dev', 'name': '개발자', 'agents': []},
            {'id': 'non_dev', 'name': '비개발자', 'agents': []},
          ]);
        }
        if (path == '/agents') return json({'agents': [], 'failures': {}});
        if (path == '/accounts') return json(accounts);
        if (path == '/trackers') {
          return json([
            {'id': 'none', 'name': '연결 안 함', 'hint': '', 'ready': true},
            {'id': 'github', 'name': 'GitHub', 'hint': '저장소 owner/name', 'ready': true},
          ]);
        }
        if (path == '/projects' && req.method == 'GET') {
          if (who == null) return json({'detail': '계정을 먼저 고른다'}, 401);
          return json(projects.where((p) => (p['members'] as List).any((m) => (m as Map)['id'] == who)).toList());
        }
        if (path == '/projects' && req.method == 'POST') {
          final body = jsonDecode(req.body) as Map<String, dynamic>;
          if ((body['name'] as String).isEmpty) return json({'detail': '프로젝트 이름은 1~30자여야 한다'}, 422);
          saved.add(body);
          final made = {
            'id': 'p3', 'name': body['name'], 'tracker': body['tracker'], 'target': body['target'], 'guide': '',
            'members': accounts.where((a) => (body['members'] as List).contains(a['id'])).toList(),
            'channels': [channel('c20', '요청')], 'team_chat_id': 't3',
          };
          projects.add(made);
          return json(made, 201);
        }
        if (path.endsWith('/channels') && req.method == 'POST') {
          final name = (jsonDecode(req.body) as Map)['name'] as String;
          final project = projects.firstWhere((p) => path.contains(p['id'] as String));
          final channels = project['channels'] as List;
          if (channels.any((c) => (c as Map)['name'] == name)) return json({'detail': '이미 있는 채널이다: $name'}, 409);
          final made = channel('c${channels.length + 10}', name)..['builtin'] = false;
          channels.add(made);
          return json(made, 201);
        }
        if (path.startsWith('/conversations/') && req.method == 'GET') {
          final id = path.split('/').last;
          return json({'conversation': {'id': id}, 'messages': messages[id] ?? []});
        }
        if (path.endsWith('/messages') && req.method == 'POST') {
          final id = path.split('/')[2];
          final text = (jsonDecode(req.body) as Map)['text'] as String;
          (messages[id] ??= []).add({'role': 'user', 'content': text, 'author': who});
          return http.Response.bytes(utf8.encode('event: done\ndata: {"type": "done"}\n\n'), 200,
              headers: {'content-type': 'text/event-stream'});
        }
        return http.Response('없음', 404);
      });
}

Future<ChatController> signedIn(FakeHost host, String account) async {
  final ctrl = ChatController(HostClient(client: host.client), pollEvery: null);
  await ctrl.checkHost();
  await ctrl.chooseAccount(account);
  return ctrl;
}

void main() {
  test('연결하면 계정 목록을 불러오고, 계정을 고르기 전에는 프로젝트를 부르지 않는다', () async {
    final host = FakeHost();
    final ctrl = ChatController(HostClient(client: host.client), pollEvery: null);
    await ctrl.checkHost();
    expect(ctrl.connected, isTrue);
    expect(ctrl.accounts.map((a) => a['name']), ['지수', '현우', '서연']);
    expect(ctrl.me, isNull);
    expect(ctrl.projects, isEmpty);
  });

  test('계정을 고르면 내 프로젝트와 첫 채널이 열리고 모드는 내 직군이다', () async {
    final host = FakeHost();
    final ctrl = await signedIn(host, 'hyunwoo');
    expect(ctrl.projects.map((p) => p['name']), ['쇼핑앱', '사내 예약 시스템']);
    expect(ctrl.projectId, 'p1');
    expect(ctrl.conversationId, 'c1');
    expect(ctrl.placeName, '# 요청');
    expect(ctrl.currentPresetId, 'dev');
    expect(host.accountHeaders.last, 'hyunwoo');
    final first = ctrl.timeline.items.single as UserMessage;
    expect(first.author, 'jisoo');
  });

  test('비개발자로 들어가면 비개발자 모드이고 속한 프로젝트만 보인다', () async {
    final ctrl = await signedIn(FakeHost(), 'jisoo');
    expect(ctrl.currentPresetId, 'non_dev');
    expect(ctrl.projects.map((p) => p['name']), ['쇼핑앱']);
    expect(ctrl.members.map((m) => m['name']), ['지수', '현우']);
  });

  test('팀 채팅을 열고 보내면 내 이름으로 남는다', () async {
    final host = FakeHost();
    final ctrl = await signedIn(host, 'hyunwoo');
    await ctrl.open('t1');
    expect(ctrl.inTeamChat, isTrue);
    expect(ctrl.placeName, '팀 채팅');
    await ctrl.send('로그인 고쳤어요');
    expect(host.messages['t1']!.single['author'], 'hyunwoo');
    expect((ctrl.timeline.items.single as UserMessage).author, 'hyunwoo');
  });

  test('다른 사람이 쓴 글은 다시 불러올 때 반영된다', () async {
    final host = FakeHost();
    final ctrl = await signedIn(host, 'jisoo');
    await ctrl.open('t1');
    await ctrl.refreshOpen();
    expect(ctrl.timeline.items, isEmpty);
    host.messages['t1'] = [
      {'role': 'user', 'content': '배포 끝났어요', 'author': 'hyunwoo'},
    ];
    await ctrl.refreshOpen();
    expect((ctrl.timeline.items.single as UserMessage).text, '배포 끝났어요');
  });

  test('다른 프로젝트의 채널을 열면 그 프로젝트로 바뀐다', () async {
    final ctrl = await signedIn(FakeHost(), 'hyunwoo');
    await ctrl.open('c9');
    expect(ctrl.projectId, 'p2');
    expect(ctrl.members.map((m) => m['name']), ['현우']);
  });

  test('채널을 추가하면 지금 프로젝트에 붙고 그 채널을 연다', () async {
    final ctrl = await signedIn(FakeHost(), 'hyunwoo');
    expect(await ctrl.createChannel('디자인'), isNull);
    expect((ctrl.project!['channels'] as List).last['name'], '디자인');
    expect(ctrl.placeName, '# 디자인');
    expect(await ctrl.createChannel('디자인'), contains('이미 있는 채널'));
  });

  test('프로젝트를 만들면 그 프로젝트의 첫 채널을 연다', () async {
    final host = FakeHost();
    final ctrl = await signedIn(host, 'seoyeon');
    expect(ctrl.projects, isEmpty);
    expect(ctrl.conversationId, isNull);
    final error = await ctrl.saveProject({'name': '디자인 시스템', 'tracker': 'none', 'target': '', 'guide': '', 'members': ['seoyeon']});
    expect(error, isNull);
    expect(ctrl.projectId, 'p3');
    expect(ctrl.conversationId, 'c20');
    expect(await ctrl.saveProject({'name': '', 'tracker': 'none', 'target': '', 'guide': '', 'members': []}), contains('1~30자'));
  });

  test('계정을 바꾸면 처음 화면으로 돌아간다', () async {
    final ctrl = await signedIn(FakeHost(), 'hyunwoo');
    ctrl.signOut();
    expect(ctrl.me, isNull);
    expect(ctrl.projects, isEmpty);
    expect(ctrl.client.account, isNull);
  });
}
