import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'package:agent_desktop/api/host_client.dart';
import 'package:agent_desktop/state/chat_controller.dart';

http.Response json(String body, int status) =>
    http.Response.bytes(utf8.encode(body), status, headers: {'content-type': 'application/json; charset=utf-8'});

/// 가짜 호스트: 경로별 JSON 응답. 채널 추가 요청을 기록한다.
class FakeHost {
  FakeHost({this.team});

  Map<String, dynamic>? team;
  final List<Map<String, dynamic>> channels = [
    {'id': 'c1', 'name': '요청', 'preset_id': 'non_dev', 'builtin': true},
    {'id': 'c2', 'name': '회의', 'preset_id': 'non_dev', 'builtin': true},
    {'id': 'c3', 'name': '진행', 'preset_id': 'non_dev', 'builtin': true},
  ];
  final List<String> opened = [];

  http.Client get client => MockClient((req) async {
        Object? body;
        final path = req.url.path;
        if (path == '/health') {
          body = {'ok': true};
        } else if (path == '/presets') {
          body = [
            {'id': 'dev', 'name': '개발자', 'agents': []},
            {'id': 'non_dev', 'name': '비개발자', 'agents': []},
          ];
        } else if (path == '/agents') {
          body = {'agents': [], 'failures': {}};
        } else if (path == '/team') {
          body = team ?? {'ok': false, 'error': '팀 저장소가 설정되지 않았다'};
        } else if (path == '/channels' && req.method == 'GET') {
          body = channels;
        } else if (path == '/channels' && req.method == 'POST') {
          final name = (jsonDecode(req.body) as Map)['name'] as String;
          if (channels.any((c) => c['name'] == name)) {
            return json(jsonEncode({'detail': '이미 있는 채널이다: $name'}), 409);
          }
          final made = {'id': 'c${channels.length + 1}', 'name': name, 'preset_id': 'non_dev', 'builtin': false};
          channels.add(made);
          return json(jsonEncode(made), 201);
        } else if (path.startsWith('/conversations/')) {
          final id = path.split('/').last;
          opened.add(id);
          body = {
            'conversation': {'id': id, 'preset_id': 'non_dev'},
            'messages': id == 'c1'
                ? [
                    {'role': 'user', 'content': '안녕'},
                  ]
                : [],
          };
        } else {
          return http.Response('없음', 404);
        }
        return json(jsonEncode(body), 200);
      });
}

Map<String, dynamic> teamWith(String me, String role) => {
      'ok': true,
      'team': {
        'name': '쇼핑앱팀',
        'members': [
          {'id': 'jisoo', 'name': '지수', 'role': 'non_dev'},
          {'id': 'hyunwoo', 'name': '현우', 'role': 'dev'},
        ],
        'guide': {},
      },
      'me': {'id': me, 'name': me == 'hyunwoo' ? '현우' : '지수', 'role': role},
    };

void main() {
  test('호스트에 연결하면 채널을 불러오고 첫 채널을 연다', () async {
    final host = FakeHost();
    final ctrl = ChatController(HostClient(client: host.client));
    await ctrl.checkHost();
    expect(ctrl.connected, isTrue);
    expect(ctrl.channels.map((c) => c['name']), ['요청', '회의', '진행']);
    expect(ctrl.channelId, 'c1');
    expect(ctrl.timeline.items, hasLength(1));
  });

  test('팀을 못 읽으면 팀 이름 대신 오류를 둔다', () async {
    final ctrl = ChatController(HostClient(client: FakeHost().client));
    await ctrl.checkHost();
    expect(ctrl.teamName, isNull);
    expect(ctrl.teamError, contains('저장소'));
    expect(ctrl.members, isEmpty);
  });

  test('내 직군이 개발자면 개발자 모드로 시작한다', () async {
    final ctrl = ChatController(HostClient(client: FakeHost(team: teamWith('hyunwoo', 'dev')).client));
    await ctrl.checkHost();
    expect(ctrl.teamName, '쇼핑앱팀');
    expect(ctrl.meId, 'hyunwoo');
    expect(ctrl.currentPresetId, 'dev');
    expect(ctrl.members.map((m) => m['name']), ['지수', '현우']);
  });

  test('내 직군이 비개발자면 비개발자 모드로 시작하고 바꿀 수 있다', () async {
    final ctrl = ChatController(HostClient(client: FakeHost(team: teamWith('jisoo', 'non_dev')).client));
    await ctrl.checkHost();
    expect(ctrl.currentPresetId, 'non_dev');
    ctrl.setPreset('dev');
    await ctrl.checkHost(); // 다시 연결해도 내가 고른 모드를 덮어쓰지 않는다
    expect(ctrl.currentPresetId, 'dev');
  });

  test('채널을 바꾸면 그 채널의 대화를 불러온다', () async {
    final host = FakeHost();
    final ctrl = ChatController(HostClient(client: host.client));
    await ctrl.checkHost();
    await ctrl.openChannel('c2');
    expect(ctrl.channelId, 'c2');
    expect(ctrl.timeline.items, isEmpty);
    expect(host.opened.last, 'c2');
  });

  test('채널을 추가하면 목록 끝에 붙고 그 채널을 연다', () async {
    final host = FakeHost();
    final ctrl = ChatController(HostClient(client: host.client));
    await ctrl.checkHost();
    final error = await ctrl.createChannel('디자인');
    expect(error, isNull);
    expect(ctrl.channels.last['name'], '디자인');
    expect(ctrl.channelId, 'c4');
  });

  test('이미 있는 채널 이름이면 오류 메시지를 돌려준다', () async {
    final ctrl = ChatController(HostClient(client: FakeHost().client));
    await ctrl.checkHost();
    expect(await ctrl.createChannel('요청'), contains('이미 있는 채널'));
    expect(ctrl.channels, hasLength(3));
  });
}
