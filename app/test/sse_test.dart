import 'dart:convert';

import 'package:agent_desktop/api/sse.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  test('이벤트 하나가 두 조각으로 나뉘어 와도 하나로 복원한다', () async {
    final frame = utf8.encode('event: text_delta\ndata: {"text":"안녕"}\n\n');
    final cut = frame.length - 5; // 한글 바이트 중간에서 자른다
    final events = await parseSse(Stream.fromIterable([frame.sublist(0, cut), frame.sublist(cut)])).toList();
    expect(events, [('text_delta', '{"text":"안녕"}')]);
  });

  test('여러 이벤트가 한 조각에 붙어 와도 나눈다', () async {
    final bytes = utf8.encode('event: a\ndata: 1\n\nevent: b\ndata: 2\n\n');
    final events = await parseSse(Stream.value(bytes)).toList();
    expect(events, [('a', '1'), ('b', '2')]);
  });

  test('CRLF 줄바꿈도 처리한다', () async {
    final bytes = utf8.encode('event: done\r\ndata: {}\r\n\r\n');
    expect(await parseSse(Stream.value(bytes)).toList(), [('done', '{}')]);
  });
}
