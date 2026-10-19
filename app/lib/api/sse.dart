import 'dart:convert';

/// 바이트 스트림을 `(event, data)` 쌍으로 바꾼다.
///
/// 네트워크 조각은 아무 데서나 잘린다 — 한글 UTF-8 바이트 한가운데서도.
/// 그래서 디코딩은 스트림 변환기로 하고(조각을 이어서 해석한다), 빈 줄을 만나야
/// 이벤트 하나를 확정한다.
Stream<(String, String)> parseSse(Stream<List<int>> bytes) async* {
  var event = 'message';
  final data = <String>[];
  await for (final line in bytes.transform(utf8.decoder).transform(const LineSplitter())) {
    if (line.isEmpty) {
      if (data.isNotEmpty) yield (event, data.join('\n'));
      event = 'message';
      data.clear();
    } else if (line.startsWith('event:')) {
      event = line.substring(6).trim();
    } else if (line.startsWith('data:')) {
      data.add(line.substring(5).trimLeft());
    }
  }
}
