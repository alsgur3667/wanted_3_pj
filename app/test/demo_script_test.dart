import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

import 'package:agent_desktop/state/demo_script.dart';

import 'chat_controller_test.dart' show FakeHost, signedIn;

const sample = '''
{
  "title": "지수의 하루",
  "steps": [
    {"account": "jisoo", "channel": "요청", "text": "@매니저 결제 페이지에서 쿠폰 쓰면 금액이 이상해요",
     "images": ["docs/demo/captures/01-checkout-coupon.png"], "note": "캡처를 붙여 신고"},
    {"account": "jisoo", "channel": "팀 채팅", "text": "결제 화면 좀 이상한데…"},
    {"account": "hyunwoo", "channel": "회의", "text": "@매니저 회의 정리해 줘", "audio": "local/stt/06-release-check.mp3"}
  ]
}
''';

void main() {
  test('대본을 읽으면 장면마다 계정 · 채널 · 대사 · 첨부 · 설명이 있다', () {
    final s = DemoScript.parse(sample);
    expect(s.title, '지수의 하루');
    expect(s.steps, hasLength(3));
    expect(s.steps[0].account, 'jisoo');
    expect(s.steps[0].channel, '요청');
    expect(s.steps[0].images, ['docs/demo/captures/01-checkout-coupon.png']);
    expect(s.steps[0].note, '캡처를 붙여 신고');
    expect(s.steps[1].images, isEmpty);
    expect(s.steps[1].audio, isNull);
    expect(s.steps[2].audio, 'local/stt/06-release-check.mp3');
  });

  test('저장소의 실제 대본은 모두 읽히고, 통합본이 맨 위에서 세 대본의 장면을 모두 담는다', () {
    final root = findDemoRoot(Directory.current.path)!;
    final scripts = loadDemoScripts(root);
    expect(scripts, hasLength(Directory('$root/$demoFolder').listSync().where((f) => f.path.endsWith('.json')).length));
    final full = scripts.first;
    expect(full.title, contains('통합'));
    final rest = scripts.skip(1).expand((s) => s.steps).map((s) => '${s.account}|${s.channel}|${s.text}').toList()..sort();
    final mine = full.steps.map((s) => '${s.account}|${s.channel}|${s.text}').toList()..sort();
    expect(mine, rest);
  });

  test('대본 폴더는 실행 파일 위치에서 위로 올라가며 찾는다', () {
    final root = Directory.systemTemp.createTempSync('demo');
    final play = Directory('${root.path}/docs/demo/play')..createSync(recursive: true);
    File('${play.path}/01.json').writeAsStringSync(sample);
    final deep = Directory('${root.path}/app/build/windows/x64/runner/Release')..createSync(recursive: true);
    final found = findDemoRoot(deep.path);
    expect(found, isNotNull);
    expect(Directory(found!).absolute.path, root.absolute.path);
    expect(loadDemoScripts(found).map((s) => s.title), ['지수의 하루']);
    expect(findDemoRoot(Directory.systemTemp.path), isNull);
    root.deleteSync(recursive: true);
  });

  test('대본 한 줄을 적용하면 계정을 바꾸고 채널을 열고 첨부와 대사를 채운다. 보내지는 않는다', () async {
    final root = Directory.systemTemp.createTempSync('demo');
    File('${root.path}/docs/demo/captures/01-checkout-coupon.png')
      ..createSync(recursive: true)
      ..writeAsBytesSync([1, 2, 3]);
    final host = FakeHost();
    final ctrl = await signedIn(host, 'hyunwoo');
    final step = DemoScript.parse(sample).steps[0];

    final warning = await ctrl.applyDemoStep(step, root: root.path);

    expect(warning, isNull);
    expect(ctrl.me!['id'], 'jisoo');
    expect(ctrl.placeName, '# 요청');
    expect(ctrl.pendingImages.single, endsWith('01-checkout-coupon.png'));
    expect(File(ctrl.pendingImages.single).isAbsolute, isTrue);
    expect(ctrl.draft, '@매니저 결제 페이지에서 쿠폰 쓰면 금액이 이상해요');
    final version = ctrl.draftVersion;
    expect(host.bodies.where((b) => b.containsKey('text')), isEmpty); // 보내기는 발표자가 누른다
    await ctrl.applyDemoStep(step, root: root.path);
    expect(ctrl.draftVersion, version + 1); // 같은 대사여도 다시 채운다
    root.deleteSync(recursive: true);
  });

  test('팀 채팅 장면은 그 프로젝트의 팀 채팅을 연다', () async {
    final ctrl = await signedIn(FakeHost(), 'jisoo');
    await ctrl.applyDemoStep(DemoScript.parse(sample).steps[1], root: Directory.systemTemp.path);
    expect(ctrl.inTeamChat, isTrue);
    expect(ctrl.draft, '결제 화면 좀 이상한데…');
  });

  test('없는 첨부 파일은 붙이지 않고 알린다. 대사는 채운다', () async {
    final ctrl = await signedIn(FakeHost(), 'hyunwoo');
    final warning = await ctrl.applyDemoStep(DemoScript.parse(sample).steps[2], root: Directory.systemTemp.path);
    expect(warning, contains('06-release-check.mp3'));
    expect(ctrl.pendingAudio, isNull);
    expect(ctrl.draft, '@매니저 회의 정리해 줘');
  });

  test('없는 채널 이름이면 알린다', () async {
    final ctrl = await signedIn(FakeHost(), 'hyunwoo');
    final warning = await ctrl.applyDemoStep(
        const DemoStep(account: 'hyunwoo', channel: '없는채널', text: '안녕'), root: Directory.systemTemp.path);
    expect(warning, contains('없는채널'));
  });

  test('계정이 같으면 다시 고르지 않는다(지금 열린 화면을 지키려고)', () async {
    final host = FakeHost();
    final ctrl = await signedIn(host, 'hyunwoo');
    final before = host.calls.length;
    await ctrl.applyDemoStep(const DemoStep(account: 'hyunwoo', channel: '개발', text: '안녕'),
        root: Directory.systemTemp.path);
    expect(ctrl.placeName, '# 개발');
    expect(host.calls.skip(before).where((c) => c.contains('/projects')), isEmpty);
  });

  test('대화 비우기는 지금 프로젝트의 채널과 팀 채팅을 비우고 화면도 비운다', () async {
    final host = FakeHost();
    host.messages['c2'] = [{'role': 'user', 'content': '개발 채널 글', 'author': 'hyunwoo'}];
    host.messages['t1'] = [{'role': 'user', 'content': '팀 채팅 글', 'author': 'jisoo'}];
    host.messages['c9'] = [{'role': 'user', 'content': '다른 프로젝트', 'author': 'hyunwoo'}];
    final ctrl = await signedIn(host, 'hyunwoo');
    expect(ctrl.timeline.items, isNotEmpty); // 첫 채널(#요청)에 지수의 글

    final removed = await ctrl.clearProjectChats();

    expect(removed, 3);
    expect(host.messages.keys, ['c9']); // 다른 프로젝트는 그대로
    expect(ctrl.timeline.items, isEmpty);
    expect(host.calls.where((c) => c.startsWith('DELETE /conversations/')), hasLength(4)); // 요청 · 개발 · 진행 · 팀 채팅
  });
}
