import 'package:flutter/material.dart';

import '../theme.dart';

/// 기록의 단계 이름과 화면 글자. 판정은 QA 칸에서 일어난다.
const stageLabels = {
  'design': '설계',
  'acceptance': '인수 시험',
  'implement': '구현',
  'test': '시험',
  'review': '리뷰',
  'look': '화면 대조',     // 11/08 실행기가 리뷰와 QA 사이에 찍은 화면을 기준 그림과 대조한다
  'qa': 'QA',
  'submit': '보고',
};

const _stageOf = {'arbitrate': 'qa', 'prepare': 'design'};

const _extraLabels = {'arbitrate': '판정', 'prepare': '준비', 'integrate': '합치기', 'give_up': '포기', 'decision': '사람 결정'};   // 막대 칸이 아닌 단계. 합치기는 통합 브랜치를 쓰는 실행에서만 칸이 된다

String stageLabel(String? step) => _extraLabels[step] ?? stageLabels[step] ?? step ?? '';

/// 단계 막대. 끝난 칸은 채우고, 지금 칸은 빛이 흐른다. 동시에 도는 막대는 같은 [animation] 으로 함께 움직인다.
class StageBar extends StatelessWidget {
  const StageBar({
    super.key,
    required this.done,
    required this.current,
    required this.moving,
    required this.animation,
    this.showLabels = true,
    this.integrating = false,
  });

  final List<String> done;
  final String? current;
  final bool moving;
  final Animation<double> animation;
  final bool showLabels;
  final bool integrating;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final now = _stageOf[current] ?? current;
    final stages = <String, String>{
      for (final entry in stageLabels.entries) ...{
        if (integrating && entry.key == 'submit') 'integrate': _extraLabels['integrate']!,
        entry.key: entry.value,
      },
    };
    return Row(
      children: [
        for (final entry in stages.entries) ...[
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                _Cell(
                  filled: done.contains(entry.key),
                  active: entry.key == now,
                  moving: moving,
                  animation: animation,
                ),
                if (showLabels) ...[
                  const SizedBox(height: 4),
                  Text(
                    entry.value,
                    maxLines: 1,
                    overflow: TextOverflow.clip,
                    style: TextStyle(
                      fontSize: 11.5,
                      color: entry.key == now ? c.accent : c.muted,
                      fontWeight: entry.key == now ? FontWeight.w800 : FontWeight.w500,
                    ),
                  ),
                ],
              ],
            ),
          ),
          if (entry.key != 'submit') const SizedBox(width: 3),
        ],
      ],
    );
  }
}

class _Cell extends StatelessWidget {
  const _Cell({required this.filled, required this.active, required this.moving, required this.animation});

  final bool filled, active, moving;
  final Animation<double> animation;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final base = Container(
      height: 6,
      // 유리 대신 칠한 모양: 값을 보여 주는 막대 · 어두운 원문 판이라 색이 곧 뜻이다(glass_test 의 «상자가 아닌 것»)
      decoration: ShapeDecoration(
        color: filled ? c.accent : (active ? c.accent.withValues(alpha: 0.3) : c.border),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(3)),
      ),
    );
    if (!active || !moving) return base;
    return AnimatedBuilder(
      animation: animation,
      builder: (context, _) {
        final at = animation.value * 2.6 - 1.3;
        return ClipRRect(
          borderRadius: BorderRadius.circular(3),
          child: Container(
            height: 6,
            decoration: BoxDecoration(
              gradient: LinearGradient(
                begin: Alignment(at - 0.7, 0),
                end: Alignment(at + 0.7, 0),
                colors: [c.accent.withValues(alpha: 0.3), c.accent, c.accent.withValues(alpha: 0.3)],
              ),
            ),
          ),
        );
      },
    );
  }
}

/// 깜빡이는 점. [moving] 이 아니면 그대로 있다.
class BlinkDot extends StatelessWidget {
  const BlinkDot({super.key, required this.animation, required this.moving, this.size = 8});

  final Animation<double> animation;
  final bool moving;
  final double size;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    Widget dot(double alpha) => Container(
      width: size,
      height: size,
      decoration: BoxDecoration(color: c.accent.withValues(alpha: alpha), shape: BoxShape.circle),
    );
    if (!moving) return dot(0.5);
    return AnimatedBuilder(
      animation: animation,
      builder: (context, _) => dot(0.35 + 0.65 * (1 - (animation.value * 2 - 1).abs())),
    );
  }
}
