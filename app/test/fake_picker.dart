import 'package:flutter_test/flutter_test.dart';

import 'package:agent_desktop/platform/path_picker.dart';

/// 시험용 선택 창. 다음에 돌려줄 값을 미리 넣어 두고, 어떤 제목으로 열렸는지 남긴다(11/12)
class FakePicker implements PathPicker {
  FakePicker({this.available = true});

  @override
  bool available;

  /// 다음 folder() 가 돌려줄 값. null 이면 취소한 것처럼
  String? nextFolder;

  /// 다음 files() 가 돌려줄 값. 비면 취소한 것처럼
  List<String> nextFiles = const [];

  final List<String> titles = [];

  @override
  Future<String?> folder({required String title}) async {
    titles.add(title);
    return nextFolder;
  }

  @override
  Future<List<String>> files({required String title}) async {
    titles.add(title);
    return nextFiles;
  }
}

/// 이 시험 동안 앱 전체의 선택 창을 가짜로 바꾼다
FakePicker usePicker({bool available = true}) {
  final fake = FakePicker(available: available);
  final before = pathPicker;
  pathPicker = fake;
  addTearDown(() => pathPicker = before);
  return fake;
}
