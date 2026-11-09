import 'dart:async';

import 'package:flutter/material.dart';

import '../../state/automation_controller.dart';
import '../glass.dart';
import '../theme.dart';
import 'header.dart';
import 'marks.dart';
import 'stage_bar.dart';

/// 기록 탭(시안 «기록 탭 · 지난 실행과 추세»): 저장소 · 기간 거르기, 요약 숫자, 문제 원인 순위, 역할 · 모델 표, 지난 실행.
/// 실행을 누르면 그 실행의 «끝난 뒤» 화면으로 간다. 방향은 덩어리 실행을 한 줄로 묶는다.
class HistoryView extends StatefulWidget {
  const HistoryView({super.key, required this.ctrl, required this.header, required this.onOpenRun});

  final AutomationController ctrl;
  final HeaderBuilder header;
  final ValueChanged<String> onOpenRun;

  @override
  State<HistoryView> createState() => _HistoryViewState();
}

const _days = {'30': '최근 30일', '7': '최근 7일', 'all': '전체'};

class _HistoryViewState extends State<HistoryView> {
  @override
  void initState() {
    super.initState();
    unawaited(widget.ctrl.loadHistory());
  }

  @override
  Widget build(BuildContext context) {
    final ctrl = widget.ctrl;
    final c = context.colors;
    final data = ctrl.history;
    final repos = ((data?['repos'] as List?) ?? const []).cast<String>();
    final repo = ctrl.historyRepo ?? '';
    final filters = [
      _Labeled(
        label: '저장소',
        child: SmallSelect<String>(
          key: const Key('history-repo'),
          value: repos.contains(repo) ? repo : '',
          items: {'': '전체', for (final r in repos) r: r},
          onChanged: (v) => unawaited(ctrl.filterHistory(repo: v.isEmpty ? null : v, days: ctrl.historyDays)),
        ),
      ),
      _Labeled(
        label: '기간',
        child: SmallSelect<String>(
          key: const Key('history-days'),
          value: ctrl.historyDays == null ? 'all' : '${ctrl.historyDays}',
          items: _days,
          onChanged: (v) => unawaited(ctrl.filterHistory(repo: ctrl.historyRepo, days: v == 'all' ? null : int.parse(v))),
        ),
      ),
    ];
    return Column(
      key: const Key('history-view'),
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        widget.header(null, filters),
        Expanded(
          child: data == null
              ? Center(child: Text(ctrl.historyFailed ? '기록을 읽지 못했어요. 호스트가 켜져 있는지 확인해 주세요.' : '기록을 읽는 중이에요', style: TextStyle(color: c.muted)))
              : _Body(data: data, onOpenRun: widget.onOpenRun, panelsOpen: ctrl.historyPanelsOpen, onTogglePanels: ctrl.toggleHistoryPanels),
        ),
      ],
    );
  }
}

class _Labeled extends StatelessWidget {
  const _Labeled({required this.label, required this.child});

  final String label;
  final Widget child;

  @override
  Widget build(BuildContext context) {
    return Row(mainAxisSize: MainAxisSize.min, children: [Text(label, style: TextStyle(fontSize: 13, color: context.colors.text)), const SizedBox(width: 6), child]);
  }
}

/// 11/09 사용자 요청: 작은 창에서 실행 표가 보기 불편할 만큼 작아졌다.
/// 위쪽 두 상자는 경계 막대의 손잡이로 접고 펴며, 표가 [minTable] 보다 낮아지면 화면 전체를 스크롤한다(표 머리줄은 위에 붙는다).
class _Body extends StatelessWidget {
  const _Body({required this.data, required this.onOpenRun, required this.panelsOpen, required this.onTogglePanels});

  final Map<String, dynamic> data;
  final ValueChanged<String> onOpenRun;
  final bool panelsOpen;
  final VoidCallback onTogglePanels;

  /// 실행 표가 이보다 낮아지면 화면 전체를 스크롤한다
  static const minTable = 220.0;

  /// 표 아래 안내 글 · 여백이 차지하는 높이(대략). 표가 받는 높이를 잴 때 뺀다
  static const _below = 64.0;

  @override
  Widget build(BuildContext context) {
    final t = (data['totals'] as Map?)?.cast<String, dynamic>() ?? const {};
    final rows = ((data['rows'] as List?) ?? const []).cast<Map<String, dynamic>>();
    final problems = ((data['problems'] as List?) ?? const []).cast<Map<String, dynamic>>();
    final roles = ((data['roles'] as List?) ?? const []).cast<Map<String, dynamic>>();
    final tokens = t['avg_issue_tokens'] as num?;
    final cards = [
      ('합친 이슈', '${t['merged'] ?? 0} / ${t['tried'] ?? 0}'),
      ('첫 시도 통과', '${t['first_try'] ?? 0}개'),
      ('이슈당 평균 시간', t['avg_issue_sec'] == null ? '기록 없음' : minutes(t['avg_issue_sec'] as num)),
      ('이슈당 평균 토큰', tokens == null ? '기록 없음' : grouped(tokens)),
      ('거짓 완료', '${t['false_done'] ?? 0}'),
      ('사람이 합친 포기', '${t['human_merged'] ?? 0}건'),     // 11/09: 판정이 너무 엄했던 건수
    ];
    final quick = MediaQuery.maybeDisableAnimationsOf(context) ?? false;
    const side = EdgeInsets.symmetric(horizontal: 28);
    return LayoutBuilder(
      builder: (context, size) {
        final wide = size.maxWidth >= 860;
        final stats = wide
            ? Row(children: [
                for (var i = 0; i < cards.length; i++) ...[
                  if (i > 0) const SizedBox(width: 10),
                  Expanded(child: _Stat(label: cards[i].$1, value: cards[i].$2)),
                ],
              ])
            : Wrap(spacing: 10, runSpacing: 10, children: [for (final s in cards) SizedBox(width: 180, child: _Stat(label: s.$1, value: s.$2))]);
        final panels = wide
            ? IntrinsicHeight(
                child: Row(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                  Expanded(child: _Causes(rows: problems)),
                  const SizedBox(width: 12),
                  Expanded(child: _Roles(rows: roles)),
                ]),
              )
            : Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [_Causes(rows: problems), const SizedBox(height: 12), _Roles(rows: roles)]);
        return CustomScrollView(
          key: const Key('history-body'),
          slivers: [
            SliverPadding(
              padding: side,
              sliver: SliverToBoxAdapter(
                child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                  stats,
                  _Fold(open: panelsOpen, quick: quick, child: Padding(padding: const EdgeInsets.only(top: 13), child: panels)),
                  _PanelsToggle(open: panelsOpen, quick: quick, onTap: onTogglePanels),
                  const SizedBox(height: 8),
                ]),
              ),
            ),
            // 위쪽을 놓은 뒤 표가 받을 높이를 재서 한 화면에 맞출지, 화면 전체를 스크롤할지 정한다(접는 동안에도 다시 잰다)
            SliverLayoutBuilder(builder: (context, cons) {
              final room = cons.viewportMainAxisExtent - cons.precedingScrollExtent - _below;
              const pad = EdgeInsets.fromLTRB(28, 0, 28, 18);
              if (room >= minTable) {
                return SliverPadding(
                  padding: pad,
                  sliver: SliverFillRemaining(
                    key: const Key('history-fit'),
                    hasScrollBody: true,
                    child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                      Expanded(child: _RunsTable(rows: rows, onOpenRun: onOpenRun)),
                      const SizedBox(height: 10),
                      const _Note(),
                    ]),
                  ),
                );
              }
              return SliverPadding(
                padding: pad,
                sliver: SliverMainAxisGroup(
                  key: const Key('history-scroll'),
                  slivers: [
                    _RunsTable.slivers(context, rows: rows, onOpenRun: onOpenRun),
                    const SliverToBoxAdapter(child: Padding(padding: EdgeInsets.only(top: 10), child: _Note())),
                  ],
                ),
              );
            }),
          ],
        );
      },
    );
  }
}

/// 위쪽 두 상자. 접으면 높이가 0 으로 줄며 흐려지고, 펴면 원래 크기로 돌아온다(0.22초)
class _Fold extends StatelessWidget {
  const _Fold({required this.open, required this.quick, required this.child});

  final bool open, quick;
  final Widget child;

  @override
  Widget build(BuildContext context) {
    final d = quick ? Duration.zero : const Duration(milliseconds: 220);
    return ClipRect(
      child: AnimatedAlign(
        key: const Key('history-panels'),
        alignment: Alignment.topCenter,
        heightFactor: open ? 1 : 0,
        duration: d,
        curve: Curves.easeInOut,
        child: IgnorePointer(
          ignoring: !open,
          child: ExcludeSemantics(excluding: !open, child: AnimatedOpacity(opacity: open ? 1 : 0, duration: d, child: child)),
        ),
      ),
    );
  }
}

/// 두 상자와 실행 표 사이의 경계 막대. 가운데 손잡이를 누르면 두 상자가 함께 접히고 펴진다.
/// 접힌 동안 손잡이에 무엇이 접혔는지 이름을 보인다
class _PanelsToggle extends StatelessWidget {
  const _PanelsToggle({required this.open, required this.quick, required this.onTap});

  final bool open, quick;
  final VoidCallback onTap;

  static const _name = '문제 원인 순위 · 역할과 모델';

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    return Padding(
      padding: const EdgeInsets.only(top: 8),
      child: Tooltip(
        message: open ? '$_name 접기' : '$_name 펼치기',
        child: MouseRegion(
          cursor: SystemMouseCursors.click,
          child: GestureDetector(
            key: const Key('history-panels-toggle'),
            behavior: HitTestBehavior.opaque,
            onTap: onTap,
            child: SizedBox(
              height: 22,
              // 손잡이가 반투명 유리라 선이 뒤로 지나가면 비쳐 보인다. 선을 손잡이 양쪽 두 조각으로 나눠 그린다
              child: Row(children: [
                Expanded(child: Container(key: const Key('history-divider-left'), height: 3, color: c.border)),
                const SizedBox(width: 6),
                DecoratedBox(
                  key: const Key('history-panels-grip'),
                  decoration: glass(context, radius: 10, shadow: false),
                  child: Padding(
                    padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 1),
                    child: Row(mainAxisSize: MainAxisSize.min, children: [
                      AnimatedRotation(
                        turns: open ? 0 : 0.5,
                        duration: quick ? Duration.zero : const Duration(milliseconds: 220),
                        child: Icon(Icons.keyboard_arrow_up, size: 16, color: c.muted),
                      ),
                      if (!open) ...[const SizedBox(width: 4), Text(_name, style: TextStyle(fontSize: 12, color: c.muted))],
                    ]),
                  ),
                ),
                const SizedBox(width: 6),
                Expanded(child: Container(key: const Key('history-divider-right'), height: 3, color: c.border)),
              ]),
            ),
          ),
        ),
      ),
    );
  }
}

class _Note extends StatelessWidget {
  const _Note();

  @override
  Widget build(BuildContext context) {
    return Text(
      '거짓 완료: 합쳤다고 했지만 통합 브랜치 최종 시험에서 떨어진 이슈. 오판: 사람이 표시한 수(인수 시험 줄은 판정이 시험이 틀렸다고 본 수).',
      style: TextStyle(fontSize: 12.5, color: softText(context)),
    );
  }
}

class _Stat extends StatelessWidget {
  const _Stat({required this.label, required this.value});

  final String label, value;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    return Panel(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        mainAxisSize: MainAxisSize.min,
        children: [
          Text(label, style: TextStyle(fontSize: 12, color: softText(context))),
          const SizedBox(height: 2),
          Text(value, maxLines: 1, overflow: TextOverflow.ellipsis, style: TextStyle(fontSize: 23, fontWeight: FontWeight.w800, color: c.text)),
        ],
      ),
    );
  }
}

class _Causes extends StatelessWidget {
  const _Causes({required this.rows});

  final List<Map<String, dynamic>> rows;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final shown = rows.take(6).toList();
    final top = shown.isEmpty ? 1 : (shown.first['count'] as num).toDouble();
    return Panel(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text('문제 원인 순위', style: TextStyle(fontSize: 14, fontWeight: FontWeight.w800, color: c.text)),
          const SizedBox(height: 9),
          if (shown.isEmpty) Text('기록된 문제가 없어요', style: TextStyle(fontSize: 13, color: softText(context))),
          for (final r in shown)
            Padding(
              padding: const EdgeInsets.only(bottom: 9),
              child: Row(children: [
                SizedBox(width: 150, child: Text(problemWord(r['kind'] as String?), style: TextStyle(fontSize: 13, color: c.text))),
                const SizedBox(width: 9),
                Expanded(
                  child: Align(
                    alignment: Alignment.centerLeft,
                    child: FractionallySizedBox(
                      widthFactor: ((r['count'] as num) / top).clamp(0.04, 1.0).toDouble(),
                      // 유리 대신 칠한 모양: 값을 보여 주는 막대 · 어두운 원문 판이라 색이 곧 뜻이다(glass_test 의 «상자가 아닌 것»)
                      child: Container(height: 10, decoration: ShapeDecoration(color: linkColor(context), shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(5)))),
                    ),
                  ),
                ),
                const SizedBox(width: 9),
                SizedBox(width: 34, child: Text('${r['count']}', style: TextStyle(fontSize: 13, color: c.text))),
              ]),
            ),
        ],
      ),
    );
  }
}

class _Roles extends StatelessWidget {
  const _Roles({required this.rows});

  final List<Map<String, dynamic>> rows;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    Widget line(List<Widget> cells, {bool head = false}) => Padding(
          padding: const EdgeInsets.only(bottom: 7),
          child: Row(children: [
            Expanded(child: cells[0]),
            for (final cell in cells.skip(1)) ...[const SizedBox(width: 8), SizedBox(width: 64, child: cell)],
          ]),
        );
    Text head(String s) => Text(s, style: TextStyle(fontSize: 12, fontWeight: FontWeight.w700, color: softText(context)));
    Text cell(String s, {Color? color, bool bold = false}) =>
        Text(s, maxLines: 1, overflow: TextOverflow.ellipsis, style: TextStyle(fontSize: 13, color: color ?? c.text, fontWeight: bold ? FontWeight.w700 : FontWeight.w400));
    // 시안 순서: 역할(구현 · 인수 시험 · 리뷰 · 판정 · 설계 · 화면 대조)마다 모델 이름 순
    const order = ['implement', 'acceptance', 'review', 'arbitrate', 'design', 'look'];
    int rank(Map<String, dynamic> r) {
      final i = order.indexOf(r['step'] as String? ?? '');
      return i < 0 ? order.length : i;
    }
    final sorted = [...rows]..sort((a, b) {
        final byRole = rank(a).compareTo(rank(b));
        return byRole != 0 ? byRole : '${a['model']}'.compareTo('${b['model']}');
      });
    return Panel(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text('역할과 모델', style: TextStyle(fontSize: 14, fontWeight: FontWeight.w800, color: c.text)),
          const SizedBox(height: 7),
          line([head('역할 · 모델'), head('호출'), head('평균'), head('지적'), head('오판')]),
          if (sorted.isEmpty) Text('호출 기록이 없어요', style: TextStyle(fontSize: 13, color: softText(context))),
          for (final r in sorted.take(8))
            line([
              cell('${stageLabel(r['step'] as String?)} · ${r['model'] ?? ''}'),
              cell('${r['calls'] ?? 0}'),
              cell(r['avg_sec'] == null ? '—' : '${((r['avg_sec'] as num) / 60).toStringAsFixed(1)}분'),
              cell(r['flags'] == null ? '—' : '${r['flags']}'),
              r['misjudged'] == null
                  ? cell('—')
                  : cell('${r['misjudged']}', color: (r['misjudged'] as num) > 0 ? Tone.bad(context).fg : null, bold: (r['misjudged'] as num) > 0),
            ]),
        ],
      ),
    );
  }
}

class _RunsTable extends StatelessWidget {
  const _RunsTable({required this.rows, required this.onOpenRun});

  final List<Map<String, dynamic>> rows;
  final ValueChanged<String> onOpenRun;

  @override
  Widget build(BuildContext context) {
    return Container(
      decoration: glass(context, radius: 12),
      clipBehavior: Clip.antiAlias,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          _head(context),
          Expanded(
            child: rows.isEmpty
                ? _empty(context)
                : ListView.builder(itemCount: rows.length, itemBuilder: (context, i) => _row(context, rows, i, onOpenRun)),
          ),
        ],
      ),
    );
  }

  /// 화면 전체를 스크롤할 때의 표: 같은 유리 상자 안에서 머리줄은 위에 붙고 줄은 바깥 스크롤을 따라 움직인다
  static Widget slivers(BuildContext context, {required List<Map<String, dynamic>> rows, required ValueChanged<String> onOpenRun}) {
    final dark = Theme.of(context).brightness == Brightness.dark;
    // 붙어 있는 머리줄 아래로 줄이 비치지 않게, 유리 면과 같은 색을 불투명하게 칠한다
    final solid = Color.alphaBlend(context.colors.card.withValues(alpha: dark ? 0.55 : 0.62), Theme.of(context).scaffoldBackgroundColor);
    return DecoratedSliver(
      decoration: glass(context, radius: 12),
      sliver: SliverMainAxisGroup(slivers: [
        PinnedHeaderSliver(
          child: ClipRRect(
            borderRadius: const BorderRadius.vertical(top: Radius.circular(12)),
            child: ColoredBox(color: solid, child: _head(context)),
          ),
        ),
        if (rows.isEmpty)
          SliverToBoxAdapter(child: SizedBox(height: 120, child: _empty(context)))
        else
          SliverList.builder(itemCount: rows.length, itemBuilder: (context, i) => _row(context, rows, i, onOpenRun)),
      ]),
    );
  }

  static Widget _head(BuildContext context) {
    Text head(String s) => Text(s, style: TextStyle(fontSize: 12, fontWeight: FontWeight.w700, color: softText(context)));
    return _HeadRow(key: const Key('history-runs-head'), cells: [head('실행'), head('합침'), head('포기'), head('건너뜀'), head('시간'), head('토큰'), head('결과')]);
  }

  static Widget _empty(BuildContext context) => Center(child: Text('이 기간에 실행 기록이 없어요', style: TextStyle(color: softText(context))));

  static Widget _row(BuildContext context, List<Map<String, dynamic>> rows, int i, ValueChanged<String> onOpenRun) {
    final c = context.colors;
    Text count(Object? v) => Text(v == null ? '—' : '$v', style: TextStyle(fontSize: 13, color: c.text));
    final r = rows[i];
    final open = r['open'] as String?;
    final direction = r['kind'] == 'direction';
    final bad = r['bad'] == true;
    return _RunRow(
      key: Key('history-row-${r['id']}'),
      cells: [
        Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          open == null
              ? Text(shortTime(r['started_at']), style: TextStyle(fontSize: 13, fontWeight: FontWeight.w700, color: c.text))
              : LinkText(shortTime(r['started_at']), onTap: () => onOpenRun(open)),
          if (direction) Text('방향 · 덩어리 ${r['chunks'] ?? 0} · 이슈 ${r['issues'] ?? 0}', style: TextStyle(fontSize: 11.5, color: softText(context))),
        ]),
        count(r['merged']),
        count(r['gave_up']),
        count(r['skipped']),
        Text(minutes(r['sec'] as num?), style: TextStyle(fontSize: 13, color: c.text)),
        Text(grouped(r['tokens'] as num?), style: TextStyle(fontSize: 13, color: c.text)),
        Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text(r['result'] as String? ?? '', style: TextStyle(fontSize: 13, color: bad ? Tone.bad(context).fg : c.text)),
          if (direction && (r['text'] as String? ?? '').isNotEmpty)
            Text(r['text'] as String, maxLines: 1, overflow: TextOverflow.ellipsis, style: TextStyle(fontSize: 12, color: softText(context))),
        ]),
      ],
      last: i == rows.length - 1,
    );
  }
}

class _HeadRow extends StatelessWidget {
  const _HeadRow({super.key, required this.cells});

  final List<Widget> cells;

  @override
  Widget build(BuildContext context) => _RunRow(cells: cells);
}

class _RunRow extends StatelessWidget {
  const _RunRow({super.key, required this.cells, this.last = false});

  final List<Widget> cells;
  final bool last;

  static const _widths = [66.0, 66.0, 66.0, 76.0, 76.0];

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 15, vertical: 9),
      decoration: BoxDecoration(border: last ? null : Border(bottom: BorderSide(color: c.border))),
      child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
        SizedBox(width: 128, child: cells[0]),
        for (var i = 0; i < _widths.length; i++) ...[const SizedBox(width: 10), SizedBox(width: _widths[i], child: cells[i + 1])],
        const SizedBox(width: 10),
        Expanded(child: cells[6]),
      ]),
    );
  }
}
