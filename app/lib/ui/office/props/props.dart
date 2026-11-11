// 원본 office.js(MIT, Copyright (c) 2026 cheoyu)를 참조해 새로 짰다. 라이선스 전문: assets/licenses/office_js_LICENSE.txt
import 'dart:ui';

import '../office_palette.dart';
import '../office_plan.dart';
import 'desk_props.dart';
import 'lounge_props.dart';
import 'meeting_props.dart';
import 'office_extra_props.dart';
import 'pantry_props.dart';
import 'play_props.dart';
import 'prop_motion.dart';

/// 여섯 파일을 차례로 불러 처음 true 인 곳에서 멈춘다. 시각이 0 보다 크면 움직이는 부분을 덧그린다(11/11).
/// [busy] 는 지금 일하는 사람 수, [working] 은 이 책상에 일하는 사람이 앉아 있는지.
bool drawProp(Canvas canvas, OfficeProp p, OfficePalette pal, {double t = 0, int busy = 0, bool working = false}) {
  final drawn = drawDeskProp(canvas, p, pal) ||
      drawOfficeExtraProp(canvas, p, pal, t: t) ||
      drawMeetingProp(canvas, p, pal) ||
      drawPantryProp(canvas, p, pal) ||
      drawLoungeProp(canvas, p, pal) ||
      drawPlayProp(canvas, p, pal);
  drawPropMotion(canvas, p, t: t, busy: busy, working: working);
  return drawn;
}
