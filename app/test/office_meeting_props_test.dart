import 'dart:ui';

import 'package:agent_desktop/ui/office/office_palette.dart';
import 'package:agent_desktop/ui/office/office_plan.dart';
import 'package:agent_desktop/ui/office/props/meeting_props.dart';
import 'package:agent_desktop/ui/office/props/props.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  const pal = OfficePalette.dark;
  final scene = OfficeScene.standard();
  OfficeProp one(String k) => scene.props.firstWhere((p) => p.kind == k);

  test('회의실 네 종류는 true, 그 밖은 false', () {
    final c = Canvas(PictureRecorder());
    for (final k in ['glassX', 'glassY', 'meetingTable', 'stool']) {
      expect(drawMeetingProp(c, one(k), pal), isTrue, reason: k);
    }
    for (final k in ['vending', 'barStool', 'deskPod']) {
      expect(drawMeetingProp(c, scene.props.firstWhere((p) => p.kind == k), pal), isFalse, reason: k);
    }
  });

  test('유리 채움 색은 반투명이다', () {
    for (final p in [OfficePalette.dark, OfficePalette.light]) {
      expect((p.glass.a * 255).round(), lessThan(255));
    }
  });

  test('glassX 조각이 문 자리를 덮지 않는다', () {
    final glass = scene.props.where((p) => p.kind == 'glassX').toList();
    expect(glass, isNotEmpty);
    for (final p in glass) {
      expect(p.x, scene.room.ow);
      expect(p.y <= 4.1 && 4.1 <= p.y + p.d, isFalse);
    }
  });

  test('회의실 가구를 그려도 예외가 없고 의자는 여섯 개', () {
    final rec = PictureRecorder();
    final c = Canvas(rec);
    for (final p in scene.props) {
      drawProp(c, p, pal);
    }
    rec.endRecording();
    expect(scene.props.where((p) => p.kind == 'stool').length, 6);
  });
}
