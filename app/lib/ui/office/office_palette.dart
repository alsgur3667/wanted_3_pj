// 원본 office.js(MIT, Copyright (c) 2026 cheoyu)를 참조해 새로 짰다. 라이선스 전문: assets/licenses/office_js_LICENSE.txt
import 'dart:ui';

const officeCat = Color(0xFFE0A050);
const officeCatDark = Color(0xFFB87A34);
const officeCushion = Color(0xFFE07B4F);
const officeRackLedOff = Color(0xFF3C4842);
const officeRackLedAmber = Color(0xFFE0903A);
const officeRackLedGreen = Color(0xFF5CC07A);
const officeArcadeBody = Color(0xFF2E2350);

/// 원본 office.js 의 dark 색 묶음 중 방 껍데기에 쓰는 것.
class OfficePalette {
  final Color wood1, wood2, woodLine, tileA, tileB, carpet, carpetLine;
  final Color wallL, wallR, wallTop, trim, deskL, bubble, bubbleInk;
  final Color mat, rug, rugEdge;
  final Color deskTop, deskR, monitor, screenOff, chair, couch, couchD;
  final Color counter, counterL, counterR, metal, glass, glassEdge;
  final Color text, tagBg, plant, pot, shadow;
  final List<Color> book;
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
    required this.deskTop,
    required this.deskR,
    required this.monitor,
    required this.screenOff,
    required this.chair,
    required this.couch,
    required this.couchD,
    required this.counter,
    required this.counterL,
    required this.counterR,
    required this.metal,
    required this.glass,
    required this.glassEdge,
    required this.text,
    required this.tagBg,
    required this.plant,
    required this.pot,
    required this.shadow,
    required this.book,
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
    deskTop: Color(0xFF8A6A4C),
    deskR: Color(0xFF5C4431),
    monitor: Color(0xFF18181A),
    screenOff: Color(0xFF26282C),
    chair: Color(0xFF2D2D32),
    couch: Color(0xFF5B6B8C),
    couchD: Color(0xFF4A587A),
    counter: Color(0xFFD9D4C9),
    counterL: Color(0xFFA9A397),
    counterR: Color(0xFF958F84),
    metal: Color(0xFF8D939A),
    glass: Color(0x1AA0C8E6),
    glassEdge: Color(0x59BEDCF0),
    text: Color(0xFFECEBE6),
    tagBg: Color(0xC7141413),
    plant: Color(0xFF4F8A52),
    pot: Color(0xFF9A5B3C),
    shadow: Color(0x47000000),
    book: [Color(0xFFC96442), Color(0xFF3B8EE0), Color(0xFF5F9A4C), Color(0xFFC9A24C), Color(0xFF8B6BE6)],
  );

  static const light = OfficePalette(
    wood1: Color(0xFFE6D3B6),
    wood2: Color(0xFFDFCAAB),
    woodLine: Color(0x1F785A32),
    tileA: Color(0xFFF4F4F1),
    tileB: Color(0xFFE6E7E3),
    carpet: Color(0xFFC9D3DC),
    carpetLine: Color(0x09000000),
    wallL: Color(0xFFF4EFE6),
    wallR: Color(0xFFE8E1D4),
    wallTop: Color(0xFFFBF8F2),
    trim: Color(0xFFCFC5B3),
    deskL: Color(0xFFA8825A),
    bubble: Color(0xFFFFFFFF),
    bubbleInk: Color(0xFF1C1C1A),
    mat: Color(0xFFBFD8C4),
    rug: Color(0xFFC4D4CB),
    rugEdge: Color(0xFFA9BCB1),
    deskTop: Color(0xFFC89F72),
    deskR: Color(0xFF946F4B),
    monitor: Color(0xFF2A2A2E),
    screenOff: Color(0xFF3A3D44),
    chair: Color(0xFF4A4A52),
    couch: Color(0xFF7D93C4),
    couchD: Color(0xFF6A80B0),
    counter: Color(0xFFFBFAF7),
    counterL: Color(0xFFD9D4C9),
    counterR: Color(0xFFC9C3B6),
    metal: Color(0xFFB5BCC4),
    glass: Color(0x29AAD2EB),
    glassEdge: Color(0x8C78A0BE),
    text: Color(0xFF1C1C1A),
    tagBg: Color(0xE6FFFFFF),
    plant: Color(0xFF5A9B5D),
    pot: Color(0xFFB86F4B),
    shadow: Color(0x2E3C2814),
    book: [Color(0xFFC96442), Color(0xFF3B8EE0), Color(0xFF5F9A4C), Color(0xFFC9A24C), Color(0xFF8B6BE6)],
  );
}
