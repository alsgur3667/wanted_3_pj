import 'dart:convert';
import 'dart:io';

import 'package:flutter/foundation.dart';
import 'package:http/http.dart' as http;

import '../platform/hidden_process.dart';

/// 앱을 열면 내 PC 호스트를 켠다. 터미널 · 터널을 따로 켤 필요가 없게 하려는 것이다.
/// 이미 떠 있는 호스트는 그대로 쓰고 끄지 않는다. 앱이 띄운 호스트는 앱이 사라지면 스스로 끝난다(host/agent_host/parent_watch.py).
enum HostProbe { ours, other, down }

enum HostState { checking, starting, ready, failed }

const _hostService = 'agent-host';
const _hostMain = 'agent_host/__main__.py';

/// 앱이 띄운 호스트의 기록 파일. 기본 포트(8765)는 지금처럼 host.log, 다른 포트는 host-<포트>.log 로 나눈다.
/// 두 앱(예: 확인용 빌드와 실제 앱)의 호스트가 같은 파일을 쥐면 나중에 켜진 쪽이 꺼졌다(11/13)
String hostLogPath(String? localAppData, String baseUrl) {
  final port = Uri.parse(baseUrl).port;
  return '${localAppData ?? '.'}/AgentHost/${port == 8765 ? 'host.log' : 'host-$port.log'}';
}

/// 서버 호스트 터널이 쓰는 포트(HOST_URL 기본 예). 그 /health 도 우리 호스트라고 답하므로 넘어갈 때 고르지 않는다
const tunnelPort = 8766;

/// 호스트 폴더: AGENCY_HOST_DIR → 실행 파일의 상위 폴더에서 `host/agent_host/__main__.py` 찾기
String? findHostDir(String exePath, Map<String, String> env, {bool Function(String)? exists}) {
  final has = exists ?? (String path) => File(path).existsSync();
  final fromEnv = env['AGENCY_HOST_DIR'];
  if (fromEnv != null && fromEnv.isNotEmpty && has('$fromEnv/$_hostMain')) return fromEnv;
  final parts = exePath.replaceAll('\\', '/').split('/')..removeLast();
  while (parts.isNotEmpty) {
    final dir = '${parts.join('/')}/host';
    if (has('$dir/$_hostMain')) return dir;
    parts.removeLast();
  }
  return null;
}

/// 내 PC 호스트가 쓸 주소. 기본 포트를 다른 프로그램이 쓰면 다음 빈 포트로 넘어가 앱이 멈추지 않게 한다.
/// 우리 호스트가 이미 떠 있는 포트가 먼저 나오면 그것을 쓴다. 모두 막혀 있으면 기본 주소를 돌려 이유를 보여 준다.
Future<String> pickLocalUrl(String url, Future<HostProbe> Function(String url) probe, {int tries = 10}) async {
  final base = Uri.parse(url);
  if (base.host != '127.0.0.1' && base.host != 'localhost') return url;
  for (var i = 0; i < tries; i++) {
    if (i > 0 && base.port + i == tunnelPort) continue;
    final next = base.replace(port: base.port + i).toString();
    if (await probe(next) != HostProbe.other) return next;
  }
  return url;
}

class HostSupervisor extends ChangeNotifier {
  HostSupervisor(
    this.baseUrl, {
    required Future<HostProbe> Function() probe,
    required String? Function() findHost,
    required bool Function(String python) pythonExists,
    required Future<void> Function(String python, String hostDir) start,
    required Future<String> Function() readLog,
    required Future<void> Function() delay,
    this.attempts = 60,
  })  : _probe = probe,
        _findHost = findHost,
        _pythonExists = pythonExists,
        _start = start,
        _readLog = readLog,
        _delay = delay;

  /// 실제 앱에서 쓰는 조합
  factory HostSupervisor.forDesktop(String baseUrl) {
    final logPath = hostLogPath(Platform.environment['LOCALAPPDATA'], baseUrl);
    return HostSupervisor(
      baseUrl,
      probe: () => _probeHttp(baseUrl),
      findHost: () => findHostDir(Platform.resolvedExecutable, Platform.environment),
      pythonExists: (python) => File(python).existsSync(),
      start: (python, hostDir) async {
        final extra = {'AGENT_HOST_PARENT_PID': '$pid', 'AGENT_HOST_LOG': logPath, 'AGENT_HOST_PORT': '${Uri.parse(baseUrl).port}'};
        if (Platform.isWindows) {
          // 분리 실행(detached)은 uv 실행 환경에서 콘솔 창을 띄운다. 숨긴 콘솔을 주고 띄운다(11/13, hidden_process.dart)
          startHidden(python, const ['-m', 'agent_host'], workingDirectory: hostDir, environment: {...Platform.environment, ...extra});
          return;
        }
        await Process.start(python, const ['-m', 'agent_host'], workingDirectory: hostDir, environment: extra, mode: ProcessStartMode.detached);
      },
      readLog: () async {
        final file = File(logPath);
        if (!file.existsSync()) return '';
        final lines = const LineSplitter().convert(await file.readAsString());
        return lines.skip(lines.length > 40 ? lines.length - 40 : 0).join('\n');
      },
      delay: () => Future<void>.delayed(const Duration(seconds: 1)),
    );
  }

  /// 주소에 무엇이 떠 있는지 본다
  static Future<HostProbe> probeUrl(String url) async {
    final seen = await _probeHttp(url);
    if (seen != HostProbe.down) return seen;
    // HTTP 로 답을 못 받아도 연결을 받는 프로그램이 있으면 그 포트에 호스트를 띄울 수 없다
    final uri = Uri.parse(url);
    try {
      final socket = await Socket.connect(uri.host, uri.port, timeout: const Duration(seconds: 1));
      socket.destroy();
      return HostProbe.other;
    } on Object {
      return HostProbe.down;
    }
  }

  static Future<HostProbe> _probeHttp(String baseUrl) async {
    try {
      final r = await http.get(Uri.parse('$baseUrl/health')).timeout(const Duration(seconds: 2));
      if (r.statusCode == 200) {
        final body = jsonDecode(utf8.decode(r.bodyBytes));
        if (body is Map && body['service'] == _hostService) return HostProbe.ours;
      }
      return HostProbe.other;
    } on SocketException {
      return HostProbe.down;
    } on http.ClientException {
      return HostProbe.down;
    } on FormatException {
      return HostProbe.other;
    } catch (_) {
      return HostProbe.down;   // 시간 초과: 켜지는 중일 수 있다
    }
  }

  final String baseUrl;
  final int attempts;
  final Future<HostProbe> Function() _probe;
  final String? Function() _findHost;
  final bool Function(String python) _pythonExists;
  final Future<void> Function(String python, String hostDir) _start;
  final Future<String> Function() _readLog;
  final Future<void> Function() _delay;

  HostState state = HostState.checking;
  String? message;
  String? logTail;
  Future<void>? _running;

  bool get _isLocal {
    final host = Uri.parse(baseUrl).host;
    return host == '127.0.0.1' || host == 'localhost';
  }

  /// 호스트가 준비될 때까지 기다린다. 실패하면 state 가 failed 이고 message 에 이유가 있다
  Future<void> ensureRunning() => _running ??= _ensure().whenComplete(() => _running = null);

  void _set(HostState next, {String? why, String? log}) {
    state = next;
    message = why;
    logTail = log;
    notifyListeners();
  }

  Future<void> _ensure() async {
    if (!_isLocal) return _set(HostState.ready);   // 팀 호스트는 이 PC 가 켜지 않는다
    _set(HostState.checking);
    final first = await _probe();
    if (first == HostProbe.ours) return _set(HostState.ready);
    final port = Uri.parse(baseUrl).port;
    if (first == HostProbe.other) {
      return _set(HostState.failed, why: '다른 프로그램이 $port 포트를 쓰고 있어요. 그 프로그램을 끈 뒤 다시 시도해 주세요');
    }
    final hostDir = _findHost();
    if (hostDir == null) {
      return _set(HostState.failed, why: '호스트 폴더를 찾지 못했어요. 앱을 저장소 안에서 실행하거나 AGENCY_HOST_DIR 을 정해 주세요');
    }
    final python = '$hostDir/.venv/Scripts/pythonw.exe';
    if (!_pythonExists(python)) {
      return _set(HostState.failed, why: '호스트 실행 환경이 없어요. start_app.bat 을 한 번 실행한 뒤 다시 시도해 주세요');
    }
    _set(HostState.starting);
    try {
      await _start(python, hostDir);
    } on Exception catch (e) {
      return _set(HostState.failed, why: '호스트를 실행하지 못했어요: $e');
    }
    for (var i = 0; i < attempts; i++) {
      final now = await _probe();
      if (now == HostProbe.ours) return _set(HostState.ready);
      if (now == HostProbe.other) {
        return _set(HostState.failed, why: '다른 프로그램이 $port 포트를 쓰고 있어요. 그 프로그램을 끈 뒤 다시 시도해 주세요');
      }
      await _delay();
    }
    _set(HostState.failed, why: '호스트가 제때 켜지지 않았어요. 자세히에서 기록을 확인해 주세요', log: await _readLog());
  }
}
