import 'dart:convert';
import 'dart:io';

/// 시연 대본 — 발표 때 «다음 대사»를 누르면 장면마다 계정 · 채널 · 첨부 · 대사를 채워 준다.
/// 보내기와 승인은 발표자가 앱에서 평소처럼 누른다(승인 카드가 화면에 보여야 해서). 대본은 `docs/demo/play/*.json`.
class DemoStep {
  const DemoStep({
    required this.account,
    required this.channel,
    required this.text,
    this.images = const [],
    this.audio,
    this.note = '',
  });

  /// 계정 id(jisoo · hyunwoo …)
  final String account;

  /// 채널 이름(«요청» · «개발» …) 또는 «팀 채팅»
  final String channel;
  final String text;

  /// 저장소 루트 기준 경로
  final List<String> images;
  final String? audio;

  /// 발표자에게 보이는 장면 설명(«승인 카드가 뜨면 승인» 등)
  final String note;

  factory DemoStep.fromJson(Map<String, dynamic> j) => DemoStep(
        account: j['account'] as String,
        channel: j['channel'] as String,
        text: j['text'] as String? ?? '',
        images: ((j['images'] as List?) ?? const []).cast<String>(),
        audio: j['audio'] as String?,
        note: j['note'] as String? ?? '',
      );
}

class DemoScript {
  const DemoScript({required this.title, required this.steps});

  final String title;
  final List<DemoStep> steps;

  factory DemoScript.parse(String source) {
    final j = jsonDecode(source) as Map<String, dynamic>;
    return DemoScript(
      title: j['title'] as String,
      steps: (j['steps'] as List).cast<Map<String, dynamic>>().map(DemoStep.fromJson).toList(),
    );
  }
}

const demoFolder = 'docs/demo/play';

/// [start] 에서 위로 올라가며 `docs/demo/play` 가 있는 저장소 루트를 찾는다. 없으면 null(시연 줄을 숨긴다)
String? findDemoRoot(String start) {
  var dir = Directory(start).absolute;
  for (var i = 0; i < 10; i++) {
    if (Directory('${dir.path}/$demoFolder').existsSync()) return dir.path;
    final parent = dir.parent;
    if (parent.path == dir.path) return null;
    dir = parent;
  }
  return null;
}

/// 루트의 대본을 파일 이름 순서로 읽는다. 깨진 파일은 건너뛴다
List<DemoScript> loadDemoScripts(String root) {
  final files = Directory('$root/$demoFolder').listSync().whereType<File>().where((f) => f.path.endsWith('.json')).toList()
    ..sort((a, b) => a.path.compareTo(b.path));
  final scripts = <DemoScript>[];
  for (final f in files) {
    try {
      scripts.add(DemoScript.parse(f.readAsStringSync()));
    } on Object {
      continue;
    }
  }
  return scripts;
}
