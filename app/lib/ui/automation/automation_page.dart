import 'dart:async';

import 'package:flutter/material.dart';

import '../../state/automation_controller.dart';
import '../../state/office_controller.dart';
import '../glass.dart';
import '../theme.dart';
import '../office/office_layout_select.dart';
import '../office/office_page.dart';
import 'direction_bar.dart';
import 'direction_start.dart';
import 'assign_view.dart';
import 'header.dart';
import 'home_view.dart';
import 'history_view.dart';
import 'job_detail.dart';
import 'judge_view.dart';
import 'marks.dart';
import 'review_view.dart';
import 'stage_bar.dart';

/// 자동화 작업 화면(11/11 설계 2-1). «홈» 은 내가 할 일 · 도는 것 · 대기열 · 최근 끝난 것, «진행» 은 지금 도는 실행의 진행 화면,
/// «기록» 은 지난 실행과 그 끝난 뒤 화면, «사무실» 은 사무실 그림이다. 탭은 상황에 따라 저절로 바뀌지 않는다.
/// 기록을 읽어 그리기만 하고, 사람의 동작(병합 · 다시 시도 · 오판 표시)은 호스트에 맡긴다.
class AutomationPage extends StatefulWidget {
  const AutomationPage({super.key, required this.ctrl, this.office, this.reopened = 0});

  final AutomationController ctrl;
  /// 넘기면 머리에 «사무실» 탭이 생긴다(11/10). 예전 왼쪽 목록의 «사무실»을 옮겼다
  final OfficeController? office;
  /// 왼쪽 메뉴를 다시 누른 횟수. 바뀌면 이슈 상세 · 보고서 · 고른 실행을 닫고 탭의 맨 위 화면으로 돌아간다(11/09)
  final int reopened;

  @override
  State<AutomationPage> createState() => _AutomationPageState();
}

/// 열린 이슈 로그와, 닫으면 돌아갈 곳
class _OpenJob {
  const _OpenJob(this.number, this.title, this.backLabel);

  final int number;
  final String title, backLabel;
}

class _AutomationPageState extends State<AutomationPage> with SingleTickerProviderStateMixin {
  late final AnimationController _flow = AnimationController(vsync: this, duration: const Duration(milliseconds: 1800));
  _OpenJob? _job;
  String _tab = 'home';
  String? _historyRun;     // 기록 탭에서 고른 실행의 끝난 뒤 화면
  String? _report;         // 보고서를 연 실행
  bool _assigning = false;  // «이슈 맡기기» 화면을 열었다(11/11)
  String? _judge;          // 판단 화면을 연 작업(11/09)

  @override
  void initState() {
    super.initState();
    unawaited(widget.ctrl.open());
    final p = widget.ctrl.pendingOpen;
    if (p != null) {
      widget.ctrl.pendingOpen = null;
      // 만드는 도중에 알림을 보내지 않도록 첫 그림 뒤에 연다
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted) _openJob({'number': p.number, 'job': p.job, 'title': p.title});
      });
    }
  }

  @override
  void didUpdateWidget(AutomationPage old) {
    super.didUpdateWidget(old);
    if (old.reopened == widget.reopened) return;
    final hadJob = _job != null;
    _job = null;     // 바로 뒤에 build 가 돈다. 빌드 중에 알림을 보내지 않도록 컨트롤러 정리는 다음 틱에 한다
    _report = null;
    _assigning = false;
    _historyRun = null;
    _judge = null;
    _tab = 'home';     // 왼쪽 메뉴를 다시 누르면 홈으로(11/11)
    if (hadJob) scheduleMicrotask(widget.ctrl.closeJob);
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    _syncFlow();
  }

  /// 흐르는 점은 진행 탭에만 쓴다. 움직임 줄이기 설정이거나 다른 탭이면 멈춘다
  void _syncFlow() {
    if (MediaQuery.of(context).disableAnimations || _tab != 'progress') {
      _flow.stop();
    } else if (!_flow.isAnimating) {
      unawaited(_flow.repeat());
    }
  }

  @override
  void dispose() {
    _flow.dispose();
    // 화면을 닫는 동안은 트리가 잠겨 있다. 알림을 보내면 왼쪽 메뉴 같은 다른 위젯이 단언에 걸리므로 한 박자 늦춘다(11/10)
    final ctrl = widget.ctrl;
    scheduleMicrotask(() {
      ctrl.closeJob();
      ctrl.close();
    });
    super.dispose();
  }

  void _openJob(Map<String, dynamic> issue, {String backLabel = '자동화 작업으로 돌아가기'}) {
    if (issue['job'] == null) return;     // 시작 전 이슈에는 볼 기록이 없다
    setState(() => _job = _OpenJob((issue['number'] as num).toInt(), issue['title'] as String? ?? '', backLabel));
    unawaited(widget.ctrl.openJob(issue['job'] as String));
  }

  void _openJudge(Map<String, dynamic> issue) {
    final job = issue['job'] as String?;
    if (job != null) setState(() => _judge = job);
  }

  /// 전환 카드의 이슈 칩(번호)에서 그 이슈의 작업을 찾아 판단 화면을 연다
  void _judgeNumber(int number) {
    final issues = ((widget.ctrl.run?['issues'] as List?) ?? const []).cast<Map<String, dynamic>>();
    final found = issues.where((i) => i['number'] == number && i['job'] != null).firstOrNull;
    if (found != null) {
      _openJudge(found);
    } else {
      ScaffoldMessenger.maybeOf(context)?.showSnackBar(SnackBar(content: Text('#$number 의 작업 기록을 찾지 못했어요')));
    }
  }

  void _closeJob() {
    setState(() => _job = null);
    widget.ctrl.closeJob();
  }

  void _pickTab(String tab) {
    setState(() {
      _tab = tab;
      _historyRun = null;
    });
    _syncFlow();
  }

  Widget _header(String? subtitle, List<Widget> trailing) =>
      AutomationHeader(tab: _tab, onTab: _pickTab, subtitle: subtitle, trailing: trailing, office: widget.office != null);

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(
      listenable: widget.ctrl,
      builder: (context, _) {
        final ctrl = widget.ctrl;
        final job = _job;
        if (job != null) {
          return JobDetail(ctrl: ctrl, number: job.number, title: job.title, onBack: _closeJob, backLabel: job.backLabel);
        }
        final judge = _judge;
        if (judge != null) {
          return JudgeView(ctrl: ctrl, jobId: judge, onBack: () => setState(() => _judge = null), backLabel: '돌아가기');
        }
        if (_assigning) {
          return AssignView(ctrl: ctrl, onClose: () => setState(() => _assigning = false));
        }
        final report = _report;
        if (report != null) {
          return ReportView(
            ctrl: ctrl,
            runId: report,
            onBack: () => setState(() => _report = null),
            backLabel: _tab == 'history' ? '끝난 뒤 화면으로 돌아가기' : '자동화 작업으로 돌아가기',
          );
        }
        final office = widget.office;
        if (_tab == 'office' && office != null) {
          return Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              _header(null, [OfficeLayoutSelect(ctrl: office)]),
              if (ctrl.disconnected) _Banner(color: context.colors.danger, text: _hostLost),
              Expanded(
                child: OfficePage(
                  active: true,
                  ctrl: office,
                  onOpenIssue: (n, job, t) => _openJob({'number': n, 'job': job, 'title': t}, backLabel: '사무실로 돌아가기'),
                ),
              ),
            ],
          );
        }
        if (_tab == 'history') {
          final run = _historyRun;
          if (run != null) {
            return ReviewView(
              ctrl: ctrl,
              runId: run,
              header: _header,
              onOpenJob: (issue) => _openJob(issue, backLabel: '끝난 뒤 화면으로 돌아가기'),
              onReport: (id) => setState(() => _report = id),
              onOpenRun: (id) => setState(() => _historyRun = id),
              onJudge: _openJudge,
              trailing: [TextButton(onPressed: () => setState(() => _historyRun = null), child: const Text('기록으로 돌아가기'))],
            );
          }
          return HistoryView(ctrl: ctrl, header: _header, onOpenRun: (id) => setState(() => _historyRun = id));
        }
        if (_tab == 'home') {
          return Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Expanded(
                child: AutomationHome(
                  ctrl: ctrl,
                  header: (subtitle, trailing) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                    _header(subtitle, trailing),
                    if (ctrl.disconnected) _Banner(color: context.colors.danger, text: _hostLost),
                  ]),
                  onOpenRun: (id) => setState(() {
                    _tab = 'history';
                    _historyRun = id;
                  }),
                  onJudge: (job) => setState(() => _judge = job),
                  onProgress: () => _pickTab('progress'),
                  onAssign: () => setState(() => _assigning = true), // 11/11: 대화상자 대신 본문 미리보기가 있는 전체 화면
                  onNewDirection: () => unawaited(DirectionStart.open(context, ctrl)),
                ),
              ),
            ],
          );
        }
        return _Now(
          ctrl: ctrl,
          flow: _flow,
          onOpen: _openJob,
          header: _header,
          onReport: (id) => setState(() => _report = id),
          onLastRun: (id) => setState(() {
            _tab = 'history';
            _historyRun = id;
          }),
          onJudge: _judgeNumber,
        );
      },
    );
  }
}

class _Now extends StatelessWidget {
  const _Now({required this.ctrl, required this.flow, required this.onOpen, required this.header, required this.onReport, required this.onLastRun, this.onJudge});

  final AutomationController ctrl;
  final Animation<double> flow;
  final void Function(Map<String, dynamic>) onOpen;
  final HeaderBuilder header;
  final ValueChanged<String> onReport;
  /// 도는 실행이 없을 때 «마지막 실행 보기»: 기록 탭에서 그 실행의 끝난 뒤 화면을 연다
  final ValueChanged<String> onLastRun;
  final ValueChanged<int>? onJudge;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final run = ctrl.run;
    final issues = ((run?['issues'] as List?) ?? const []).cast<Map<String, dynamic>>();
    final alive = run?['alive'] == true;
    final dead = run?['status'] == 'running' && !alive;
    final hasRun = run != null && run['status'] == 'running';     // 멈춘 실행(프로세스 사라짐)은 띠와 함께 그대로 보인다
    final lastRun = run?['id'] as String?;
    return LayoutBuilder(
      builder: (context, size) {
        final wide = size.maxWidth >= 1100;
        final list = _ListView(key: const Key('automation-list'), issues: issues, alive: alive, flow: flow, onOpen: onOpen);
        final board = _BoardView(key: const Key('automation-board'), issues: issues, alive: alive, flow: flow, onOpen: onOpen);
        final top = <Widget>[
            header(hasRun ? '${run['repo'] ?? ''} · ${_runWord(run['status'] as String?, alive)}' : null, [
              if (hasRun && run['has_report'] == true) TextButton(onPressed: () => onReport(run['id'] as String), child: const Text('실행 보고서')),
              SegmentedButton<String>(
                showSelectedIcon: false,
                segments: const [
                  ButtonSegment(value: 'a', label: Text('A 목록')),
                  ButtonSegment(value: 'b', label: Text('B 칸반')),
                  ButtonSegment(value: 'ab', label: Text('A+B')),
                ],
                selected: {ctrl.view},
                onSelectionChanged: (s) => unawaited(ctrl.setView(s.first)),
              ),
            ]),
            if (ctrl.direction != null) DirectionBar(ctrl: ctrl, onJudge: onJudge),
            if (hasRun && run['integration'] is Map)
              _IntegrationLine(data: (run['integration'] as Map).cast<String, dynamic>()),
            if (ctrl.disconnected)
              _Banner(color: c.danger, text: _hostLost),
            if (dead)
              _Banner(color: c.danger, text: '실행이 멈췄어요. 프로세스가 사라졌어요. 다음 실행을 시작하면 하던 작업을 이어 갑니다.'),
        ];
        final Widget content = !hasRun
            ? _NoLive(lastRun: lastRun, onLastRun: onLastRun)
            : switch (ctrl.view) {
                      'b' => board,
                      'ab' when wide => Row(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Expanded(flex: 5, child: list),
                          VerticalDivider(width: 1, color: c.border),
                          Expanded(flex: 6, child: board),
                        ],
                      ),
                      'ab' => ListView(children: [SizedBox(height: 420, child: list), Divider(height: 1, color: c.border), SizedBox(height: 460, child: board)]),
                      _ => list,
                    };
        // 좁은 창에서는 머리 · 방향 띠가 길어져 아래 칸이 모자란다. 그때는 화면 전체를 굴린다
        if (size.maxWidth < 600) {
          return ListView(children: [...top, SizedBox(height: size.maxHeight < 520 ? 420 : size.maxHeight - 80, child: content)]);
        }
        return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [...top, Expanded(child: content)]);
      },
    );
  }

  String _runWord(String? status, bool alive) => switch (status) {
    'running' => alive ? '진행 중' : '멈춤',
    'done' => '끝남',
    'stopped' => '남은 이슈가 있어 멈춤',
    'crashed' => '비정상 종료',
    _ => status ?? '',
  };
}

const _hostLost = '호스트에 연결되지 않았어요. 작업은 따로 돌기 때문에 계속되고 있을 수 있어요. 다시 연결되면 이어서 보여 드려요.';

class _Banner extends StatelessWidget {
  const _Banner({required this.color, required this.text});

  final Color color;
  final String text;

  @override
  Widget build(BuildContext context) {
    return Container(
      margin: const EdgeInsets.fromLTRB(28, 0, 28, 10),
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 9),
      decoration: glass(context, radius: 8, tint: color, shadow: false),
      child: Text(text, style: TextStyle(fontSize: 13.5, color: context.colors.text)),
    );
  }
}

/// 진행 탭에 도는 실행이 없을 때(11/11 설계 2-1). 끝난 뒤 화면으로 저절로 바꾸지 않고, 마지막 실행으로 가는 단추만 둔다
class _NoLive extends StatelessWidget {
  const _NoLive({required this.lastRun, required this.onLastRun});

  final String? lastRun;
  final ValueChanged<String> onLastRun;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final last = lastRun;
    return Center(
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          Text('지금 도는 실행이 없어요', style: TextStyle(fontSize: 17, fontWeight: FontWeight.w700, color: c.text)),
          const SizedBox(height: 8),
          Text('홈의 «이슈 맡기기» 나 «새 방향» 으로 시작해요.', textAlign: TextAlign.center, style: TextStyle(color: c.muted)),
          if (last != null) ...[
            const SizedBox(height: 14),
            OutlinedButton(style: lineButton(context, height: 36), onPressed: () => onLastRun(last), child: const Text('마지막 실행 보기')),
          ],
        ],
      ),
    );
  }
}

/// 통합 브랜치 진행: 브랜치, 합친 수, 지금 합치는 이슈, 초안 PR, 먼저 볼 문제 수
class _IntegrationLine extends StatelessWidget {
  const _IntegrationLine({required this.data});

  final Map<String, dynamic> data;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final merged = ((data['merged'] as List?) ?? const []).length;
    final problems = ((data['final_failed'] as List?) ?? const []).length +
        ((data['review'] as String?)?.isNotEmpty == true ? 1 : 0) +
        (data['main_conflict'] == true ? 1 : 0) +
        ((data['error'] as String?)?.isNotEmpty == true ? 1 : 0);
    Widget word(String text, {Color? color}) => Text(text, style: TextStyle(fontSize: 13, color: color ?? c.muted));
    return Padding(
      key: const Key('integration-line'),
      padding: const EdgeInsets.fromLTRB(28, 0, 28, 10),
      child: Wrap(
        spacing: 14,
        runSpacing: 4,
        children: [
          word('통합 브랜치 ${data['branch'] ?? ''}'),
          word('합친 이슈 $merged / ${data['total'] ?? merged}', color: c.text),
          if (data['merging'] != null) word('#${data['merging']} 합치는 중', color: c.text),
          if (data['pr'] != null) Text('${data['pr']}', style: TextStyle(fontSize: 13, color: c.text)),
          if (problems > 0) word('확인할 문제 $problems', color: c.danger),
        ],
      ),
    );
  }
}

/// 이슈가 들어갈 열. 끝난(합친) 이슈는 옛 호스트가 확인 대기(waiting)로 보내도 끝남이다(11/08 칸반 «끝남 0», «내가 볼 것 43»)
String columnOf(Map<String, dynamic> issue) {
  if (issue['status'] == 'done' || issue['state'] == 'done') return 'done';
  return issue['state'] as String? ?? 'queued';
}

List<Map<String, dynamic>> _inState(List<Map<String, dynamic>> issues, List<String> states) => issues.where((e) => states.contains(columnOf(e))).toList();

class _ListView extends StatelessWidget {
  const _ListView({super.key, required this.issues, required this.alive, required this.flow, required this.onOpen});

  final List<Map<String, dynamic>> issues;
  final bool alive;
  final Animation<double> flow;
  final void Function(Map<String, dynamic>) onOpen;

  @override
  Widget build(BuildContext context) {
    final queued = _inState(issues, ['queued']);
    final notStarted = queued.where((e) => e['job'] == null).toList();     // 맡았으나 작업을 시작하기 전
    final running = [..._inState(issues, ['running']), ...queued.where((e) => e['job'] != null)];
    final mine = _inState(issues, ['waiting', 'blocked', 'skipped']);
    final done = _inState(issues, ['done']);
    return ListView(
      padding: const EdgeInsets.fromLTRB(28, 4, 28, 28),
      children: [
        _Section(title: alive ? '지금 하는 일' : '하던 일', count: running.length),
        for (final e in running) _RunningCard(issue: e, alive: alive, flow: flow, onOpen: onOpen),
        if (notStarted.isNotEmpty) ...[
          _Section(title: '대기', count: notStarted.length),
          for (final e in notStarted) _SmallCard(issue: e, flow: flow, onOpen: onOpen),
        ],
        if (mine.isNotEmpty) ...[
          _Section(title: '내가 볼 것', count: mine.length),
          for (final e in mine) _SmallCard(issue: e, flow: flow, onOpen: onOpen),
        ],
        if (done.isNotEmpty) ...[
          _Section(title: '끝남', count: done.length),
          for (final e in done) _SmallCard(issue: e, flow: flow, onOpen: onOpen),
        ],
      ],
    );
  }
}

class _BoardView extends StatelessWidget {
  const _BoardView({super.key, required this.issues, required this.alive, required this.flow, required this.onOpen});

  final List<Map<String, dynamic>> issues;
  final bool alive;
  final Animation<double> flow;
  final void Function(Map<String, dynamic>) onOpen;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    Widget column(int index, String title, List<Map<String, dynamic>> rows, Widget Function(Map<String, dynamic>) card) {
      return Expanded(
        child: Padding(
          key: Key('board-column-$index'),
          padding: EdgeInsets.only(right: index == 3 ? 0 : 10),
          child: Container(
            padding: const EdgeInsets.all(10),
            decoration: glass(context, radius: 12, shadow: false),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Row(
                  children: [
                    Text(title, style: TextStyle(fontWeight: FontWeight.w800, color: c.text, fontSize: 13.5)),
                    const SizedBox(width: 6),
                    Text('${rows.length}', style: TextStyle(color: c.muted, fontSize: 13.5)),
                  ],
                ),
                const SizedBox(height: 8),
                Expanded(child: ListView(children: [for (final e in rows) card(e)])),
              ],
            ),
          ),
        ),
      );
    }

    return LayoutBuilder(
      builder: (context, size) {
        // 네 열이 주어진 폭에 들어가면 나눠 쓰고, 좁으면 옆으로 민다. 열이 잘려 보이지 않게 하려는 것이다
        const side = 28.0 + 16.0;
        final board = Row(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            column(0, '대기', _inState(issues, ['queued']), (e) => _SmallCard(issue: e, flow: flow, onOpen: onOpen)),
            column(1, '진행 중', _inState(issues, ['running']), (e) => _RunningCard(issue: e, alive: alive, flow: flow, onOpen: onOpen, compact: true)),
            column(2, '내가 볼 것', _inState(issues, ['waiting', 'blocked', 'skipped']), (e) => _SmallCard(issue: e, flow: flow, onOpen: onOpen)),
            column(3, '끝남', _inState(issues, ['done']), (e) => _SmallCard(issue: e, flow: flow, onOpen: onOpen)),
          ],
        );
        const padding = EdgeInsets.fromLTRB(28, 4, 16, 16);
        if (size.maxWidth - side >= 4 * 150) return Padding(padding: padding, child: board);
        return SingleChildScrollView(
          scrollDirection: Axis.horizontal,
          padding: padding,
          child: SizedBox(width: 4 * 170, height: size.maxHeight - 20, child: board),
        );
      },
    );
  }
}

class _Section extends StatelessWidget {
  const _Section({required this.title, required this.count});

  final String title;
  final int count;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    return Padding(
      padding: const EdgeInsets.only(top: 14, bottom: 8),
      child: Text.rich(
        TextSpan(children: [TextSpan(text: title), TextSpan(text: '  $count', style: TextStyle(color: c.muted, fontWeight: FontWeight.w500))]),
        style: TextStyle(fontSize: 15, fontWeight: FontWeight.w800, color: c.text),
      ),
    );
  }
}

/// 도는 이슈 카드: 제목, 시도와 경과 시간, 단계 막대, 지금 하는 일
class _RunningCard extends StatelessWidget {
  const _RunningCard({required this.issue, required this.alive, required this.flow, required this.onOpen, this.compact = false});

  final Map<String, dynamic> issue;
  final bool alive, compact;
  final Animation<double> flow;
  final void Function(Map<String, dynamic>) onOpen;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final current = issue['current'] as Map<String, dynamic>?;
    final moving = alive && issue['state'] == 'running';
    final now = issue['now'] as String? ?? '';
    return _CardShell(
      onTap: () => onOpen(issue),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Padding(padding: const EdgeInsets.only(top: 6, right: 8), child: BlinkDot(animation: flow, moving: moving)),
              Expanded(child: _Title(issue: issue)),
            ],
          ),
          const SizedBox(height: 4),
          Wrap(
            spacing: 8,
            children: [
              if (((issue['attempts'] as num?) ?? 0) > 0) Text('시도 ${issue['attempts']}', style: TextStyle(fontSize: 12.5, color: c.muted)),
              if (issue['started_at'] != null) Elapsed(from: issue['started_at'] as String, moving: moving),
            ],
          ),
          const SizedBox(height: 10),
          StageBar(
            done: ((issue['done_steps'] as List?) ?? const []).cast<String>(),
            current: current?['step'] as String?,
            moving: moving,
            animation: flow,
            showLabels: !compact,
            integrating: issue['integrating'] == true,
          ),
          const SizedBox(height: 8),
          Text(
            [if (current != null) stageLabel(current['step'] as String?), if (now.isNotEmpty) now].join(' · '),
            maxLines: compact ? 2 : 1,
            overflow: TextOverflow.ellipsis,
            style: TextStyle(fontSize: 13, color: c.text),
          ),
        ],
      ),
    );
  }
}

class _SmallCard extends StatelessWidget {
  const _SmallCard({required this.issue, required this.flow, required this.onOpen});

  final Map<String, dynamic> issue;
  final Animation<double> flow;
  final void Function(Map<String, dynamic>) onOpen;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final status = issue['status'] as String?;
    final word = switch (status) {
      'done' => '완료',
      'gave_up' => '포기',
      'needs_info' => '정보 부족',
      'unsafe' => '안전 검사 실패',
      'submit_failed' => '제출 실패',
      'skipped' => '건너뜀',
      _ => '대기',
    };
    final after = ((issue['after'] as List?) ?? const []).cast<num>();
    final line = switch (status) {
      'skipped' => '$word · ${issue['reason'] ?? ''}',
      null when after.isNotEmpty => after.map((n) => '#$n').join(' · ') + ' 합친 뒤 시작',
      _ => ((issue['attempts'] as num?) ?? 0) > 0 ? '$word · 시도 ${issue['attempts']}' : word,
    };
    return _CardShell(
      onTap: () => onOpen(issue),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          _Title(issue: issue),
          const SizedBox(height: 4),
          Text(line, maxLines: 3, overflow: TextOverflow.ellipsis, style: TextStyle(fontSize: 12.5, color: status == 'done' || status == null ? c.muted : c.danger)),
        ],
      ),
    );
  }
}

class _Title extends StatelessWidget {
  const _Title({required this.issue});

  final Map<String, dynamic> issue;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final title = issue['title'] as String? ?? '';
    return Wrap(
      crossAxisAlignment: WrapCrossAlignment.center,
      children: [
        Text('#${issue['number']} ', style: TextStyle(fontSize: 14, color: c.muted, fontWeight: FontWeight.w600)),
        Text(title, style: TextStyle(fontSize: 14, fontWeight: FontWeight.w700, color: c.text)),
      ],
    );
  }
}

class _CardShell extends StatelessWidget {
  const _CardShell({required this.child, required this.onTap});

  final Widget child;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.only(bottom: 8),
      child: DecoratedBox(
        decoration: glass(context, radius: 10),
        child: Material(
          color: Colors.transparent,
          borderRadius: BorderRadius.circular(10),
          child: InkWell(
            borderRadius: BorderRadius.circular(10),
            onTap: onTap,
            child: Padding(padding: const EdgeInsets.all(12), child: child),
          ),
        ),
      ),
    );
  }
}

/// 경과 시간. 도는 동안 1초마다 올라간다.
class Elapsed extends StatefulWidget {
  const Elapsed({super.key, required this.from, required this.moving});

  final String from;
  final bool moving;

  @override
  State<Elapsed> createState() => _ElapsedState();
}

class _ElapsedState extends State<Elapsed> {
  Timer? _timer;

  @override
  void initState() {
    super.initState();
    _sync();
  }

  @override
  void didUpdateWidget(Elapsed old) {
    super.didUpdateWidget(old);
    if (old.moving != widget.moving) _sync();
  }

  void _sync() {
    _timer?.cancel();
    _timer = widget.moving ? Timer.periodic(const Duration(seconds: 1), (_) => setState(() {})) : null;
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final start = DateTime.tryParse(widget.from);
    if (start == null) return const SizedBox.shrink();
    final d = DateTime.now().difference(start);
    final text = d.inHours > 0 ? '${d.inHours}시간 ${d.inMinutes % 60}분째' : '${d.inMinutes}분 ${d.inSeconds % 60}초째';
    return Text(widget.moving ? text : '', style: TextStyle(fontSize: 12.5, color: context.colors.muted));
  }
}
