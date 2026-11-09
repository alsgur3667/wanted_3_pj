import 'package:flutter/material.dart';

import 'glass.dart';

/// Claude처럼 따뜻한 크림색 바탕, 절제된 색. 포인트는 포스터의 네이비·하늘색.
class AppColors extends ThemeExtension<AppColors> {
  const AppColors({
    required this.background,
    required this.sidebar,
    required this.card,
    required this.border,
    required this.text,
    required this.muted,
    required this.accent,
    required this.userBubble,
    required this.danger,
  });

  final Color background, sidebar, card, border, text, muted, accent, userBubble, danger;

  static const light = AppColors(
    background: Color(0xFFF7F5F0),
    sidebar: Color(0xFFEFECE4),
    card: Color(0xFFFFFFFF),
    border: Color(0xFFE2DED4),
    text: Color(0xFF14233A),
    muted: Color(0xFF6B6F76),
    accent: Color(0xFF5B8FD6),
    userBubble: Color(0xFFE9E4D8),
    danger: Color(0xFFC0503A),
  );

  static const dark = AppColors(
    background: Color(0xFF1F1E1C),
    sidebar: Color(0xFF191817),
    card: Color(0xFF2A2926),
    border: Color(0xFF3A3834),
    text: Color(0xFFECEAE4),
    muted: Color(0xFF9C9890),
    accent: Color(0xFF7EA9E6),
    userBubble: Color(0xFF33312D),
    danger: Color(0xFFE07A62),
  );

  @override
  AppColors copyWith() => this;

  @override
  AppColors lerp(AppColors? other, double t) => t < 0.5 ? this : (other ?? this);
}

ThemeData buildTheme(Brightness brightness) {
  final c = brightness == Brightness.light ? AppColors.light : AppColors.dark;
  final base = ThemeData(
    brightness: brightness,
    useMaterial3: true,
    colorScheme: ColorScheme.fromSeed(seedColor: const Color(0xFF14233A), brightness: brightness)
        .copyWith(primary: c.accent, surface: c.background, onSurface: c.text, error: c.danger),
    scaffoldBackgroundColor: c.background,
    fontFamily: 'Malgun Gothic',
    extensions: [c],
  );
  return base.copyWith(
    textTheme: base.textTheme.apply(bodyColor: c.text, displayColor: c.text),
    dividerColor: c.border,
    tooltipTheme: TooltipThemeData(waitDuration: const Duration(milliseconds: 400)),
    // 대화 상자 · 메뉴도 앱의 상자와 같은 유리 테두리를 쓴다
    dialogTheme: DialogThemeData(
      backgroundColor: c.card.withValues(alpha: 0.94),
      shape: GlassBorder(brightness: brightness, rim: c.border),
    ),
    popupMenuTheme: PopupMenuThemeData(
      color: c.card.withValues(alpha: 0.96),
      shape: GlassBorder(brightness: brightness, rim: c.border, radius: 12),
    ),
  );
}

/// 다크 · 라이트 모드 전환 버튼. 처음에는 Windows 설정을 따르고, 누르면 지금과 반대 모드로 바꾼다.
class ThemeToggle extends StatelessWidget {
  const ThemeToggle({super.key, required this.mode});

  final ValueNotifier<ThemeMode> mode;

  @override
  Widget build(BuildContext context) {
    final dark = Theme.of(context).brightness == Brightness.dark;
    return IconButton(
      tooltip: dark ? '라이트 모드로' : '다크 모드로',
      visualDensity: VisualDensity.compact,
      iconSize: 18,
      onPressed: () => mode.value = dark ? ThemeMode.light : ThemeMode.dark,
      icon: Icon(dark ? Icons.light_mode_outlined : Icons.dark_mode_outlined, color: context.colors.muted),
    );
  }
}

extension AppColorsX on BuildContext {
  AppColors get colors => Theme.of(this).extension<AppColors>()!;
}
