import 'dart:ffi';

import 'package:ffi/ffi.dart';
import 'package:win32/win32.dart';

/// 콘솔 창 없이, 앱과 떨어진 프로세스를 띄운다(11/13).
///
/// uv 로 만든 실행 환경은 `pythonw.exe` 가 `python.exe` 와 같은 콘솔용 파일이다. Dart 의 분리 실행
/// (ProcessStartMode.detached = DETACHED_PROCESS)으로 띄우면 콘솔이 없는 채로 시작하고, 그 아래 진짜 파이썬이
/// 새 콘솔 창을 연다(터미널 탭이 뜬다). 숨긴 콘솔 하나를 주면(CREATE_NO_WINDOW) 그 아래 프로세스도 그것을
/// 물려받아 창이 뜨지 않는다. 호스트 쪽 실행기도 같은 이유로 같은 방법을 쓴다(host/agent_host/jobs/launcher.py, 11/11).
void startHidden(String exe, List<String> args, {required String workingDirectory, required Map<String, String> environment}) {
  final app = exe.toPcwstr();
  final line = PWSTR(commandLine([exe, ...args]).toPcwstr());
  final dir = workingDirectory.toPcwstr();
  final units = environmentBlock(environment);
  final env = calloc<Uint16>(units.length);
  env.asTypedList(units.length).setAll(0, units);
  final startup = calloc<STARTUPINFO>();
  startup.ref.cb = sizeOf<STARTUPINFO>();
  final info = calloc<PROCESS_INFORMATION>();
  try {
    const base = PROCESS_CREATION_FLAGS(0x08000000 | 0x00000200 | 0x00000400); // NO_WINDOW · NEW_PROCESS_GROUP · UNICODE_ENVIRONMENT
    // 앱이 작업 개체(job object) 안에 있으면 함께 끝나지 않게 빠져나오기를 먼저 시도하고, 막히면 그냥 띄운다
    var made = CreateProcess(app, line, null, null, false, PROCESS_CREATION_FLAGS(base | 0x01000000), env, dir, startup, info);
    if (!made.value) {
      made = CreateProcess(app, line, null, null, false, base, env, dir, startup, info);
    }
    if (!made.value) {
      throw StateError('호스트를 띄우지 못했다(오류 ${made.error})');
    }
    CloseHandle(info.ref.hThread);
    CloseHandle(info.ref.hProcess);
  } finally {
    free(app);
    free(line);
    free(dir);
    free(env);
    free(startup);
    free(info);
  }
}

/// 인자 목록을 윈도우 명령줄 한 줄로 잇는다(CommandLineToArgvW 가 거꾸로 읽는 규칙)
String commandLine(List<String> args) => args.map(_quote).join(' ');

String _quote(String arg) {
  if (arg.isNotEmpty && !arg.contains(RegExp(r'[ \t"]'))) return arg;
  final out = StringBuffer('"');
  var slashes = 0;
  for (final ch in arg.split('')) {
    if (ch == r'\') {
      slashes++;
      continue;
    }
    if (ch == '"') {
      out.write(r'\' * (slashes * 2 + 1));
    } else {
      out.write(r'\' * slashes);
    }
    slashes = 0;
    out.write(ch);
  }
  out.write(r'\' * (slashes * 2));
  out.write('"');
  return out.toString();
}

/// CreateProcessW 의 환경 묶음(UTF-16). 이름 순(대소문자 무시)으로 «이름=값\0» 을 잇고 \0 하나를 더 붙인다
List<int> environmentBlock(Map<String, String> env) {
  final keys = env.keys.toList()..sort((a, b) => a.toUpperCase().compareTo(b.toUpperCase()));
  final units = <int>[];
  for (final k in keys) {
    units
      ..addAll('$k=${env[k]}'.codeUnits)
      ..add(0);
  }
  if (units.isEmpty) units.add(0);
  units.add(0);
  return units;
}
