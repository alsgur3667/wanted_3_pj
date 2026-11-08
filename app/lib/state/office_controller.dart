import 'package:flutter/foundation.dart';

import '../api/host_client.dart';
import 'automation_controller.dart';
import 'office_model.dart';

/// 사무실 화면의 상태. run 은 AutomationController 가 읽고, 여기서는 방향 목록과 배치 선택을 더한다.
class OfficeController extends ChangeNotifier {
  OfficeController(this.auto);

  final AutomationController auto;
  HostClient get client => auto.client;

  String layout = 'a';
  String? selectedJob;
  List<Map<String, dynamic>> directions = [];

  bool _busy = false;
  bool _disposed = false;
  bool _open = false;

  OfficeSnapshot get snapshot => OfficeSnapshot.from(auto.run, directions);

  Future<void> open() async {
    if (!_open) {
      _open = true;
      auto.addListener(_onAuto);
    }
    await auto.open();
    try {
      layout = await client.officeLayout();
    } on Object {
      layout = 'a';
    }
    await _loadDirections();
    _notify();
  }

  void close() {
    if (_open) {
      _open = false;
      auto.removeListener(_onAuto);
      auto.close();
    }
    selectedJob = null;
  }

  void _onAuto() {
    if (_busy) {
      _notify();
      return;
    }
    _loadDirections().whenComplete(_notify);
  }

  Future<void> _loadDirections() async {
    if (_busy) return;
    _busy = true;
    try {
      directions = await client.directions();
    } on Object {
      // 옛 호스트에는 방향 API 가 없다. 앞 값을 둔다
    } finally {
      _busy = false;
    }
  }

  Future<void> setLayout(String next) async {
    final prev = layout;
    layout = next;
    _notify();
    try {
      await client.setOfficeLayout(next);
    } on Object {
      layout = prev;
      _notify();
    }
  }

  void select(String? jobId) {
    selectedJob = jobId;
    _notify();
  }

  void _notify() {
    if (!_disposed) notifyListeners();
  }

  @override
  void dispose() {
    if (_open) {
      _open = false;
      auto.removeListener(_onAuto);
    }
    _disposed = true;
    super.dispose();
  }
}
