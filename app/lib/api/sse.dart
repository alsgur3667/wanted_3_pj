import 'dart:convert';

/// 바이트 스트림을 `(event, data)` 쌍으로 바꾼다.
///
/// 네트워크 조각은 아무 데서나 잘린다 — 한글 UTF-8 바이트 한가운데서도.
/// 그래서 디코딩은 스트림 변환기로 하고(조각을 이어서 해석한다), 빈 줄을 만나야
/// 이벤트 하나를 확정한다.
Stream<(String, String)> parseSse(Stream<List<int>> bytes) async* {
  final parser = SseParser();
  await for (final line in bytes.transform(utf8.decoder).transform(const LineSplitter())) {
    final got = parser.feed(line);
    if (got != null) yield got;
  }
}

/// 한 줄씩 넣으면 이벤트가 끝날 때(빈 줄) `(event, data)`를 돌려준다.
/// 구독을 바로 끊어야 하는 곳(HostClient.send 의 멈추기)은 async* 대신 이것으로 직접 읽는다 —
/// async* 는 끊어도 다음 조각이 올 때까지 연결을 닫지 않는다(11/02)
class SseParser {
  var _event = 'message';
  final _data = <String>[];

  (String, String)? feed(String line) {
    if (line.isEmpty) {
      final out = _data.isNotEmpty ? (_event, _data.join('\n')) : null;
      _event = 'message';
      _data.clear();
      return out;
    }
    if (line.startsWith('event:')) {
      _event = line.substring(6).trim();
    } else if (line.startsWith('data:')) {
      _data.add(line.substring(5).trimLeft());
    }
    return null;
  }
}
