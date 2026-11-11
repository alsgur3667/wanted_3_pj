import 'package:flutter/foundation.dart';

/// 사무실 연출의 시계(11/11). 그림은 이 시각만 보고 사람 동작 · 소품 움직임을 계산한다.
/// 원본(Agent Office office.js:1500-1512)처럼 한 번에 최대 0.05초씩 간다. 창이 멈췄다 돌아와도 한꺼번에 뛰지 않는다.
class OfficeClock extends ChangeNotifier {
  static const maxStep = 0.05;

  double _seconds = 0;

  double get seconds => _seconds;

  void advance(double dt) {
    if (dt <= 0) return;
    _seconds += dt > maxStep ? maxStep : dt;
    notifyListeners();
  }
}
