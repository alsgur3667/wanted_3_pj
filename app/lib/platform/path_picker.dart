import 'dart:ffi' show Pointer;
import 'dart:io';
import 'dart:isolate';

import 'package:win32/win32.dart';

/// 폴더 · 파일 고르기 창(11/12). 앱 전체가 [pathPicker] 하나를 쓰고, 시험에서는 바꿔 끼운다.
///
/// 보통 쓰는 Flutter 파일 선택 플러그인은 윈도우 빌드에 심볼릭 링크(개발자 모드)가 필요하다.
/// 그래서 `win32` 패키지(플러그인이 아닌 Dart 코드)로 윈도우의 선택 창(IFileOpenDialog)을 바로 띄운다.
abstract class PathPicker {
  /// 이 PC 에서 선택 창을 띄울 수 있는지. 아니면 화면은 붙여 넣기 칸만 보인다
  bool get available;

  /// 폴더 하나를 고른다. 취소하면 null
  Future<String?> folder({required String title});

  /// 파일 여럿을 고른다. 취소하면 빈 목록
  Future<List<String>> files({required String title});
}

/// 앱 전체가 쓰는 선택 창. 시험에서는 가짜로 바꿔 끼운다
PathPicker pathPicker = Win32PathPicker();

class Win32PathPicker implements PathPicker {
  @override
  bool get available => Platform.isWindows;

  @override
  Future<String?> folder({required String title}) async {
    final got = await _pick(title, folder: true);
    return got.isEmpty ? null : got.first;
  }

  @override
  Future<List<String>> files({required String title}) => _pick(title, folder: false);

  Future<List<String>> _pick(String title, {required bool folder}) async {
    if (!available) return const [];
    // 선택 창은 따로 도는 isolate 에서 띄운다. 창이 떠 있는 동안에도 앱 화면이 멈추지 않는다.
    // 주인 창을 앱 창으로 정해 선택 창이 앱 위에 뜨고, 닫힐 때까지 앱 창을 누르지 못하게 한다.
    final owner = GetForegroundWindow().address;
    return Isolate.run(() => _pickSync(owner, title, folder));
  }
}

final _cancelled = HRESULT.fromWin32(ERROR_CANCELLED);

List<String> _pickSync(int owner, String title, bool folder) {
  final init = CoInitializeEx(COINIT_APARTMENTTHREADED | COINIT_DISABLE_OLE1DDE);
  try {
    final dialog = createInstance<IFileOpenDialog>(FileOpenDialog);
    try {
      var options = dialog.getOptions() | FOS_FORCEFILESYSTEM | FOS_PATHMUSTEXIST;
      options = folder ? options | FOS_PICKFOLDERS : options | FOS_ALLOWMULTISELECT | FOS_FILEMUSTEXIST;
      dialog.setOptions(options);
      final caption = title.toPcwstr();
      dialog.setTitle(caption);
      free(caption);
      try {
        dialog.show(owner == 0 ? null : HWND(Pointer.fromAddress(owner)));
      } on WindowsException catch (e) {
        if (e.hr == _cancelled) return const [];
        rethrow;
      }
      final items = dialog.getResults();
      if (items == null) return const [];
      final out = <String>[];
      for (var i = 0; i < items.getCount(); i++) {
        final item = items.getItemAt(i);
        if (item == null) continue;
        final path = item.getDisplayName(SIGDN_FILESYSPATH);
        out.add(path.toDartString());
        CoTaskMemFree(path);
        item.release();
      }
      items.release();
      return out;
    } finally {
      dialog.release();
    }
  } finally {
    if (init.isOk) CoUninitialize();
  }
}
