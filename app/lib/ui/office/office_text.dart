import 'package:flutter/foundation.dart' show visibleForTesting;
import 'package:flutter/painting.dart';

/// 사무실 그림의 모든 글자가 지나는 글꼴 경로.
const kOfficeFont = 'Malgun Gothic';
const kOfficeFontFallback = ['Malgun Gothic', 'Apple SD Gothic Neo', 'Noto Sans KR', 'Segoe UI Symbol'];

/// 시험이 사무실 그림에 쓰인 글자를 모으는 훅.
@visibleForTesting
void Function(String text)? debugOfficeTextHook;

/// 글꼴 · 대체 글꼴을 넣고 layout 까지 마친 TextPainter.
TextPainter officeTextPainter(String text, double size, FontWeight weight, Color color,
    {TextAlign align = TextAlign.left}) {
  debugOfficeTextHook?.call(text);
  return TextPainter(
    text: TextSpan(
        text: text,
        style: TextStyle(
            fontFamily: kOfficeFont,
            fontFamilyFallback: kOfficeFontFallback,
            fontSize: size,
            fontWeight: weight,
            color: color)),
    textAlign: align,
    textDirection: TextDirection.ltr,
  )..layout();
}

/// 장면 머리글 · 카드 머리글이 함께 쓰는 작은 굵은 자간 넓힌 글자.
TextStyle officeKickerStyle(Color color) => TextStyle(
    fontSize: 11, fontWeight: FontWeight.w700, letterSpacing: 2.2, color: color);
