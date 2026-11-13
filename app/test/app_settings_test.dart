import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

import 'package:agent_desktop/platform/app_settings.dart';

/// 앱 설정 파일(11/13 «알림 영역 상주 · 완전히 종료»): 닫기 동작 · 알림 풍선을 보였는지
void main() {
  late Directory dir;
  setUp(() => dir = Directory.systemTemp.createTempSync('app-settings'));
  tearDown(() => dir.deleteSync(recursive: true));

  test('파일이 없으면 기본값이다(닫으면 알림 영역)', () {
    final s = AppSettings(path: '${dir.path}/settings.json')..load();
    expect(s.closeQuits, isFalse);
    expect(s.trayHintShown, isFalse);
  });

  test('바꾼 값을 저장하고 다시 읽는다', () async {
    final path = '${dir.path}/sub/settings.json';
    final a = AppSettings(path: path)..load();
    await a.setCloseQuits(true);
    await a.markTrayHintShown();
    final b = AppSettings(path: path)..load();
    expect(b.closeQuits, isTrue);
    expect(b.trayHintShown, isTrue);
  });

  test('깨진 파일은 기본값으로 읽는다', () {
    final path = '${dir.path}/settings.json';
    File(path).writeAsStringSync('{깨짐');
    final s = AppSettings(path: path)..load();
    expect(s.closeQuits, isFalse);
  });

  test('저장 위치가 없으면 메모리에만 둔다', () async {
    final s = AppSettings(path: null)..load();
    await s.setCloseQuits(true);
    expect(s.closeQuits, isTrue);
  });

  test('저장 위치는 LOCALAPPDATA 아래 AIAgency 폴더다. 없으면 null', () {
    expect(AppSettings.defaultPath({'LOCALAPPDATA': r'C:\Users\u\AppData\Local'}), r'C:\Users\u\AppData\Local\AIAgency\settings.json');
    expect(AppSettings.defaultPath({}), isNull);
    expect(AppSettings.defaultPath({'LOCALAPPDATA': ''}), isNull);
  });

  test('값을 바꾸면 듣는 쪽에 알린다', () async {
    final s = AppSettings(path: null)..load();
    var told = 0;
    s.addListener(() => told++);
    await s.setCloseQuits(true);
    expect(told, 1);
  });
}
