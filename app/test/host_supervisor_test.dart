import 'dart:io';

import 'package:agent_desktop/host/host_supervisor.dart';
import 'package:flutter_test/flutter_test.dart';

class Rig {
  Rig({this.answers = const [], this.hostDir = 'C:/app/host', this.hasVenv = true, this.startError, String? baseUrl})
      : baseUrl = baseUrl ?? 'http://127.0.0.1:8765';

  final List<HostProbe> answers;
  final String? hostDir;
  final bool hasVenv;
  final String? startError;
  final String baseUrl;
  int probes = 0;
  final List<String> started = [];

  HostSupervisor make({int attempts = 3}) => HostSupervisor(
        baseUrl,
        probe: () async {
          final at = probes < answers.length ? probes : answers.length - 1;
          probes++;
          return answers[at];
        },
        findHost: () => hostDir,
        pythonExists: (_) => hasVenv,
        start: (python, dir) async {
          if (startError != null) throw Exception(startError);
          started.add('$python|$dir');
        },
        readLog: () async => '마지막 줄\nModuleNotFoundError: x',
        delay: () async {},
        attempts: attempts,
      );
}

void main() {
  test('이미 떠 있으면 그것을 쓴다', () async {
    final rig = Rig(answers: [HostProbe.ours]);
    final s = rig.make();
    await s.ensureRunning();
    expect(s.state, HostState.ready);
    expect(rig.started, isEmpty);
  });

  test('응답이 없으면 띄우고 준비될 때까지 기다린다', () async {
    final rig = Rig(answers: [HostProbe.down, HostProbe.down, HostProbe.ours]);
    final s = rig.make();
    await s.ensureRunning();
    expect(s.state, HostState.ready);
    expect(rig.started, hasLength(1));
    expect(rig.started.single, contains('pythonw.exe'));
    expect(rig.started.single, endsWith('|C:/app/host'));
  });

  test('다른 프로그램이 포트를 쓰면 띄우지 않고 알린다', () async {
    final rig = Rig(answers: [HostProbe.other]);
    final s = rig.make();
    await s.ensureRunning();
    expect(s.state, HostState.failed);
    expect(s.message, contains('8765'));
    expect(rig.started, isEmpty);
  });

  test('제때 켜지지 않으면 기록 끝부분을 보여 준다', () async {
    final rig = Rig(answers: [HostProbe.down]);
    final s = rig.make();
    await s.ensureRunning();
    expect(s.state, HostState.failed);
    expect(s.message, contains('켜지지'));
    expect(s.logTail, contains('ModuleNotFoundError'));
  });

  test('가상환경이 없으면 할 일을 알려 준다', () async {
    final rig = Rig(answers: [HostProbe.down], hasVenv: false);
    final s = rig.make();
    await s.ensureRunning();
    expect(s.state, HostState.failed);
    expect(s.message, contains('start_app.bat'));
    expect(rig.started, isEmpty);
  });

  test('호스트 폴더를 못 찾으면 알린다', () async {
    final s = HostSupervisor(
      'http://127.0.0.1:8765',
      probe: () async => HostProbe.down,
      findHost: () => null,
      pythonExists: (_) => true,
      start: (_, __) async {},
      readLog: () async => '',
      delay: () async {},
    );
    await s.ensureRunning();
    expect(s.state, HostState.failed);
    expect(s.message, contains('호스트 폴더'));
  });

  test('내 PC 주소가 아니면 띄우지 않는다', () async {
    final rig = Rig(answers: [HostProbe.down], baseUrl: 'http://10.0.0.5:8766');
    final s = rig.make();
    await s.ensureRunning();
    expect(rig.started, isEmpty);
    expect(rig.probes, 0);
    expect(s.state, HostState.ready);
  });

  test('실행이 실패하면 이유를 알린다', () async {
    final rig = Rig(answers: [HostProbe.down], startError: '실행 불가');
    final s = rig.make();
    await s.ensureRunning();
    expect(s.state, HostState.failed);
    expect(s.message, contains('실행 불가'));
  });

  test('다시 부르면 실패 상태에서 다시 시도한다', () async {
    final rig = Rig(answers: [HostProbe.other, HostProbe.ours]);
    final s = rig.make();
    await s.ensureRunning();
    expect(s.state, HostState.failed);
    await s.ensureRunning();
    expect(s.state, HostState.ready);
    expect(s.message, isNull);
  });

  test('켜는 동안 상태 변화를 알린다', () async {
    final rig = Rig(answers: [HostProbe.down, HostProbe.ours]);
    final s = rig.make();
    final seen = <HostState>[];
    s.addListener(() => seen.add(s.state));
    await s.ensureRunning();
    expect(seen, containsAllInOrder([HostState.checking, HostState.starting, HostState.ready]));
  });

  test('호스트 기록 파일은 기본 포트면 host.log, 다른 포트면 포트를 붙여 나눈다(두 앱이 같은 파일을 쥐지 않게, 11/13)', () {
    expect(hostLogPath('C:/Users/u/AppData/Local', 'http://127.0.0.1:8765'), 'C:/Users/u/AppData/Local/AgentHost/host.log');
    expect(hostLogPath('C:/Users/u/AppData/Local', 'http://127.0.0.1:8796'), 'C:/Users/u/AppData/Local/AgentHost/host-8796.log');
    expect(hostLogPath(null, 'http://127.0.0.1:8766'), './AgentHost/host-8766.log');
  });

  test('findHostDir는 환경 변수를 먼저 보고 상위 폴더를 찾는다', () {
    bool has(String path) => path.replaceAll('\\', '/') == 'C:/repo/host/agent_host/__main__.py' ||
        path.replaceAll('\\', '/') == 'D:/x/agent_host/__main__.py';
    expect(findHostDir('C:/repo/app/build/Release/a.exe', const {}, exists: has)?.replaceAll('\\', '/'), 'C:/repo/host');
    expect(findHostDir('C:/repo/a.exe', const {'AGENCY_HOST_DIR': 'D:/x'}, exists: has), 'D:/x');
    expect(findHostDir('E:/none/a.exe', const {}, exists: has), isNull);
  });

  group('포트에 무엇이 있나', () {
    test('아무도 안 쓰면 비어 있다', () async {
      final server = await ServerSocket.bind('127.0.0.1', 0);
      final port = server.port;
      await server.close();
      expect(await HostSupervisor.probeUrl('http://127.0.0.1:$port'), HostProbe.down);
    });

    test('연결을 받고 바로 끊는 프로그램은 다른 프로그램이다', () async {
      final server = await ServerSocket.bind('127.0.0.1', 0);
      server.listen((s) => s.destroy());
      expect(await HostSupervisor.probeUrl('http://127.0.0.1:${server.port}'), HostProbe.other);
      await server.close();
    });

    test('HTTP 가 아닌 답을 주는 프로그램은 다른 프로그램이다', () async {
      final server = await ServerSocket.bind('127.0.0.1', 0);
      server.listen((s) {
        s.write('hello there\r\n\r\n');
        s.close();
      });
      expect(await HostSupervisor.probeUrl('http://127.0.0.1:${server.port}'), HostProbe.other);
      await server.close();
    });
  });

  group('쓸 포트 고르기', () {
    Future<String> pick(Map<int, HostProbe> ports, {String url = 'http://127.0.0.1:8765', int tries = 5}) {
      return pickLocalUrl(url, (u) async => ports[Uri.parse(u).port] ?? HostProbe.down, tries: tries);
    }

    test('비어 있으면 기본 포트를 쓴다', () async {
      expect(await pick({}), 'http://127.0.0.1:8765');
    });

    test('우리 호스트가 떠 있으면 그대로 쓴다', () async {
      expect(await pick({8765: HostProbe.ours}), 'http://127.0.0.1:8765');
    });

    test('다른 프로그램이 쓰면 다음 빈 포트로 넘어간다', () async {
      expect(await pick({8765: HostProbe.other}), 'http://127.0.0.1:8767');   // 8766 은 건너뛴다
    });

    test('넘어갈 때 서버 호스트 터널 포트에 붙지 않는다', () async {
      // 터널의 /health 도 우리 호스트라고 답한다. 붙으면 내 파일 정리와 대화가 서버로 간다
      expect(await pick({8765: HostProbe.other, 8766: HostProbe.ours}), 'http://127.0.0.1:8767');
    });

    test('터널 포트를 직접 고른 것은 그대로 쓴다', () async {
      expect(await pick({8766: HostProbe.ours}, url: 'http://127.0.0.1:8766'), 'http://127.0.0.1:8766');
    });

    test('다음 포트에 우리 호스트가 있으면 그것을 쓴다', () async {
      expect(await pick({8765: HostProbe.other, 8766: HostProbe.other, 8767: HostProbe.ours}), 'http://127.0.0.1:8767');
    });

    test('모두 막혀 있으면 기본 포트로 돌려 이유를 보여 준다', () async {
      final all = {for (var p = 8765; p < 8775; p++) p: HostProbe.other};
      expect(await pick(all), 'http://127.0.0.1:8765');
    });

    test('다른 PC 호스트는 건드리지 않는다', () async {
      expect(await pick({9000: HostProbe.other}, url: 'http://10.0.0.5:9000'), 'http://10.0.0.5:9000');
    });
  });
}
