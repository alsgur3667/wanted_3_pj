import 'package:flutter_test/flutter_test.dart';

import 'package:agent_desktop/platform/hidden_process.dart';

/// 호스트를 콘솔 창 없이 띄우는 명령줄 · 환경 묶음(11/13). uv 로 만든 실행 환경은 pythonw.exe 가 콘솔용이라
/// 분리 실행(DETACHED_PROCESS)하면 그 아래 파이썬이 새 콘솔 창을 연다. 숨긴 콘솔을 주고 띄운다.
void main() {
  test('빈칸 · 따옴표가 있는 인자를 윈도우 규칙대로 감싼다', () {
    expect(commandLine([r'C:\Program Files\py\python.exe', '-m', 'agent_host']), r'"C:\Program Files\py\python.exe" -m agent_host');
    expect(commandLine(['a', '']), 'a ""');
    expect(commandLine(['say "hi"']), r'"say \"hi\""');
    expect(commandLine([r'C:\dir with space\']), r'"C:\dir with space\\"');
    expect(commandLine([r'C:\한글 폴더\python.exe']), r'"C:\한글 폴더\python.exe"');
  });

  test('환경 묶음은 이름 순(대소문자 무시)으로 «이름=값» 을 NUL 로 잇고 NUL 두 개로 끝난다', () {
    final units = environmentBlock({'b': '2', 'A': '1', 'PATH': r'C:\x'});
    expect(String.fromCharCodes(units), 'A=1\u0000b=2\u0000PATH=C:\\x\u0000\u0000');
  });

  test('빈 환경도 NUL 두 개다', () {
    expect(environmentBlock({}), [0, 0]);
  });
}
