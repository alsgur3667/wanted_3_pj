import 'dart:io';

import 'package:flutter/material.dart';

import '../schedule_section.dart' show githubPageUri;
import '../theme.dart';

/// 자동화 화면이 함께 쓰는 색 · 글자 · 작은 부품. 시안(11/06 «자동화 작업 화면 목업»)의 값을 옮겼다.
/// 기본 색은 앱 테마를 쓰고, 테마에 없는 결과 색(합침 · 포기 · 주의)과 링크 색만 여기서 정한다.
class Tone {
  const Tone(this.fg, this.bg);

  final Color fg, bg;

  static bool _dark(BuildContext context) => Theme.of(context).brightness == Brightness.dark;

  static Tone ok(BuildContext context) => _dark(context) ? const Tone(Color(0xFF7FCFA8), Color(0xFF1C3329)) : const Tone(Color(0xFF1F6448), Color(0xFFE4F1EB));
  static Tone bad(BuildContext context) => _dark(context) ? const Tone(Color(0xFFF08C76), Color(0xFF3A2420)) : const Tone(Color(0xFFA63E2A), Color(0xFFFBEDE9));
  static Tone warn(BuildContext context) => _dark(context) ? const Tone(Color(0xFFE8B36A), Color(0xFF382C1C)) : const Tone(Color(0xFF8A4F0F), Color(0xFFFDF4E3));
  static Tone gray(BuildContext context) => Tone(context.colors.muted, context.colors.sidebar);
}

Color linkColor(BuildContext context) => Theme.of(context).brightness == Brightness.dark ? const Color(0xFF8DB4E8) : const Color(0xFF2B62A8);

/// 시안의 회색 글자(#5F6369). 앱 테마의 muted 보다 조금 진하다
Color softText(BuildContext context) => Theme.of(context).brightness == Brightness.dark ? context.colors.muted : const Color(0xFF5F6369);

const mono = 'Consolas';

/// Consolas 에 한글이 없어 한글은 맑은 고딕으로 그린다
const monoFallback = ['Malgun Gothic'];

/// 문제 종류의 화면 글자(설계 «실행 기록» 문제 종류)
const problemWords = {
  'test_fail': '프로젝트 시험 실패',
  'review_fix': '리뷰 지적',
  'look_fix': '화면 대조 지적',
  'qa_code': 'QA 실패 · 코드 쪽',
  'qa_test': 'QA 실패 · 시험 쪽',
  'qa_unknown': 'QA 실패',
  'denied': '차단된 동작',
  'cli_error': 'CLI 오류',
  'timeout': '시간 초과',
  'limit': '사용 한도',
  'git_error': 'git 오류',
  'github_error': 'GitHub 오류',
  'crash': '비정상 종료',
  'merge_conflict': '합칠 때 충돌',
  'final_test_fail': '최종 시험 실패',
};

String problemWord(String? kind) => problemWords[kind] ?? kind ?? '';

/// 리뷰 지적과 판정 줄만 사람이 오판으로 표시할 수 있다(설계 160행). 호스트의 MARKABLE 과 같다
const markableKinds = {'review_fix', 'qa_code', 'qa_test', 'qa_unknown'};

/// 이슈 결과 글자와 색
(String, Tone) issueMark(BuildContext context, Map<String, dynamic> issue) {
  final status = issue['status'] as String?;
  final state = issue['state'] as String?;
  if (status == 'done' || state == 'done') return ('합침', Tone.ok(context));
  if (state == 'skipped' || status == 'skipped') return ('건너뜀', Tone.gray(context));
  return (switch (status) {
    'gave_up' => '포기',
    'needs_info' => '정보 부족',
    'unsafe' => '안전 검사 실패',
    'submit_failed' => '제출 실패',
    'blocked' => '막힘',
    _ => state == 'blocked' ? '막힘' : '포기',
  }, Tone.bad(context));
}

/// «MM-dd HH:mm»
String shortTime(Object? at) {
  final t = DateTime.tryParse('${at ?? ''}');
  if (t == null) return '';
  String two(int v) => v.toString().padLeft(2, '0');
  return '${two(t.month)}-${two(t.day)} ${two(t.hour)}:${two(t.minute)}';
}

/// 초를 «N분» · «N시간 M분» 으로
String minutes(num? sec) {
  if (sec == null) return '—';
  final m = (sec / 60).round();
  if (m < 60) return '$m분';
  return '${m ~/ 60}시간 ${m % 60}분';
}

String grouped(num? n) {
  if (n == null) return '—';
  final s = n.round().toString();
  final out = StringBuffer();
  for (var i = 0; i < s.length; i++) {
    if (i > 0 && (s.length - i) % 3 == 0) out.write(',');
    out.write(s[i]);
  }
  return out.toString();
}

/// 흰 바탕 · 옅은 테두리 카드
class Panel extends StatelessWidget {
  const Panel({super.key, required this.child, this.padding = const EdgeInsets.symmetric(horizontal: 15, vertical: 12), this.radius = 12, this.strong = false});

  final Widget child;
  final EdgeInsets padding;
  final double radius;
  final bool strong;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    return Container(
      padding: padding,
      decoration: BoxDecoration(color: c.card, border: Border.all(color: strong ? c.text : c.border), borderRadius: BorderRadius.circular(radius)),
      child: child,
    );
  }
}

/// 둥근 결과 글자(합침 · 포기 · 건너뜀)
class Pill extends StatelessWidget {
  const Pill({super.key, required this.text, required this.tone, this.round = true});

  final String text;
  final Tone tone;
  final bool round;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: EdgeInsets.symmetric(horizontal: round ? 10 : 8, vertical: round ? 4 : 2),
      decoration: BoxDecoration(color: tone.bg, borderRadius: BorderRadius.circular(round ? 999 : 6)),
      child: Text(text, style: TextStyle(fontSize: round ? 12.5 : 12, fontWeight: FontWeight.w700, color: tone.fg)),
    );
  }
}

/// 진한 바탕 단추(시안의 «승인하고 main 에 병합»)
ButtonStyle inkButton(BuildContext context, {double height = 40}) {
  final c = context.colors;
  return FilledButton.styleFrom(
    backgroundColor: c.text,
    foregroundColor: c.background,
    disabledBackgroundColor: c.border,
    minimumSize: Size(0, height),
    padding: const EdgeInsets.symmetric(horizontal: 16),
    shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(8)),
    textStyle: Theme.of(context).textTheme.labelLarge?.copyWith(fontWeight: FontWeight.w700, fontSize: 14),
  );
}

/// 테두리 단추(시안의 «PR 열기» · «요청 적어 다시 시도»)
ButtonStyle lineButton(BuildContext context, {double height = 34, double size = 13}) {
  final c = context.colors;
  return OutlinedButton.styleFrom(
    foregroundColor: c.text,
    side: BorderSide(color: c.text),
    minimumSize: Size(0, height),
    padding: const EdgeInsets.symmetric(horizontal: 12),
    shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(8)),
    textStyle: Theme.of(context).textTheme.labelLarge?.copyWith(fontWeight: FontWeight.w700, fontSize: size),
  );
}

/// 밑줄 링크 글자
class LinkText extends StatelessWidget {
  const LinkText(this.text, {super.key, required this.onTap, this.size = 13});

  final String text;
  final VoidCallback onTap;
  final double size;

  @override
  Widget build(BuildContext context) {
    final color = linkColor(context);
    return InkWell(
      onTap: onTap,
      child: Text(text, style: TextStyle(fontSize: size, fontWeight: FontWeight.w700, color: color, decoration: TextDecoration.underline, decorationColor: color)),
    );
  }
}

/// 시안의 작은 드롭다운(테두리 · 흰 바탕)
class SmallSelect<T> extends StatelessWidget {
  const SmallSelect({super.key, required this.value, required this.items, required this.onChanged, this.height = 34});

  final T value;
  final Map<T, String> items;
  final ValueChanged<T> onChanged;
  final double height;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    return Container(
      height: height,
      padding: const EdgeInsets.only(left: 10, right: 4),
      decoration: BoxDecoration(color: c.card, border: Border.all(color: c.border), borderRadius: BorderRadius.circular(7)),
      child: DropdownButtonHideUnderline(
        child: DropdownButton<T>(
          value: value,
          isDense: true,
          style: TextStyle(fontSize: 13, color: c.text, fontFamily: Theme.of(context).textTheme.bodyMedium?.fontFamily),
          items: [for (final e in items.entries) DropdownMenuItem<T>(value: e.key, child: Text(e.value))],
          onChanged: (v) {
            if (v != null) onChanged(v);
          },
        ),
      ),
    );
  }
}

/// GitHub 페이지를 기본 브라우저로 연다. https 의 github.com 주소만 연다
Future<void> openGithub(String url) async {
  final u = githubPageUri(url);
  if (u == null) return;
  try {
    if (Platform.isWindows) {
      await Process.start('rundll32', ['url.dll,FileProtocolHandler', u.toString()]);
    } else if (Platform.isMacOS) {
      await Process.start('open', [u.toString()]);
    } else {
      await Process.start('xdg-open', [u.toString()]);
    }
  } on Object catch (e) {
    debugPrint('GitHub 페이지를 열지 못했다: $e');
  }
}
