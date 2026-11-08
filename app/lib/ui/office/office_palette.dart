// 원본 office.js(MIT, Copyright (c) 2026 cheoyu)를 참조해 새로 짰다. 라이선스 전문: assets/licenses/office_js_LICENSE.txt
import 'dart:ui';

/// 원본 office.js 의 dark 색 묶음 중 방 껍데기에 쓰는 것.
class OfficePalette {
  final Color wood1, wood2, woodLine, tileA, tileB, carpet, carpetLine;
  final Color wallL, wallR, wallTop, trim, deskL, bubble, bubbleInk;
  final Color mat, rug, rugEdge;
  const OfficePalette({
    required this.wood1,
    required this.wood2,
    required this.woodLine,
    required this.tileA,
    required this.tileB,
    required this.carpet,
    required this.carpetLine,
    required this.wallL,
    required this.wallR,
    required this.wallTop,
    required this.trim,
    required this.deskL,
    required this.bubble,
    required this.bubbleInk,
    required this.mat,
    required this.rug,
    required this.rugEdge,
  });

  static const dark = OfficePalette(
    wood1: Color(0xFF4A3F35),
    wood2: Color(0xFF453A31),
    woodLine: Color(0x38000000),
    tileA: Color(0xFF3D4044),
    tileB: Color(0xFF35383C),
    carpet: Color(0xFF33404D),
    carpetLine: Color(0x0AFFFFFF),
    wallL: Color(0xFF4A4640),
    wallR: Color(0xFF3F3B36),
    wallTop: Color(0xFF5A554E),
    trim: Color(0xFF2B2926),
    deskL: Color(0xFF6E533B),
    bubble: Color(0xFFF4F3EE),
    bubbleInk: Color(0xFF1C1C1A),
    mat: Color(0xFF2F4A3A),
    rug: Color(0xFF47544F),
    rugEdge: Color(0xFF3A4541),
  );
}
