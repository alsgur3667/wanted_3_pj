import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'package:agent_desktop/api/host_client.dart';
import 'package:agent_desktop/state/automation_controller.dart';
import 'package:agent_desktop/state/office_controller.dart';

class FakeOffice {
  String layout = 'b';
  int putCount = 0;
  bool putFails = false;
  final List<String> asked = [];

  late final client = HostClient(client: MockClient(_handle));

  Future<http.Response> _handle(http.Request r) async {
    final path = r.url.path;
    asked.add(path);
    Object? body;
    if (path == '/automation/summary') {
      body = {'running': 1, 'waiting': 0, 'latest': 'r1'};
    } else if (path == '/automation/runs/r1') {
      body = {
        'id': 'r1',
        'alive': true,
        'status': 'running',
        'issues': [
          {'number': 7, 'job': 'job-7', 'title': '성운', 'state': 'running'},
        ],
      };
    } else if (path == '/automation/view') {
      body = {'view': 'a'};
    } else if (path == '/automation/directions') {
      body = [];
    } else if (path == '/automation/office-layout') {
      if (r.method == 'PUT') {
        putCount++;
        if (putFails) return http.Response('{}', 500);
        layout = (jsonDecode(r.body) as Map)['layout'] as String;
      }
      body = {'layout': layout};
    } else {
      return http.Response('{}', 404);
    }
    return http.Response.bytes(utf8.encode(jsonEncode(body)), 200);
  }
}

void main() {
  test('열면 호스트의 배치를 읽는다', () async {
    final f = FakeOffice();
    final auto = AutomationController(f.client);
    final c = OfficeController(auto);
    await c.open();
    expect(c.layout, 'b');
    c.close();
    c.dispose();
    auto.dispose();
  });

  test('배치를 바꾸면 호스트에 한 번 저장한다', () async {
    final f = FakeOffice();
    final auto = AutomationController(f.client);
    final c = OfficeController(auto);
    await c.open();
    await c.setLayout('a');
    expect(f.putCount, 1);
    expect(c.layout, 'a');
    expect(f.layout, 'a');
    c.close();
    c.dispose();
    auto.dispose();
  });

  test('저장에 실패하면 앞 값으로 돌린다', () async {
    final f = FakeOffice()..putFails = true;
    final auto = AutomationController(f.client);
    final c = OfficeController(auto);
    await c.open();
    await c.setLayout('a');
    expect(c.layout, 'b');
    c.close();
    c.dispose();
    auto.dispose();
  });

  test('자동화 화면이 닫혀도 사무실이 열려 있으면 계속 읽는다', () async {
    final f = FakeOffice();
    final auto = AutomationController(f.client);
    final c = OfficeController(auto);
    await auto.open();
    await c.open();
    auto.close();
    f.asked.clear();
    await auto.refresh();
    expect(f.asked.where((e) => e == '/automation/runs/r1').length, 1);
    expect(c.snapshot.counts.running, 1);
    c.close();
    c.dispose();
    auto.dispose();
  });
}
