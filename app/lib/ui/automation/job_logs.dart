import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter/material.dart';

import '../../api/host_client.dart';
import '../../state/automation_controller.dart';
import '../theme.dart';
import 'marks.dart';
import 'stage_bar.dart';

/// 이슈 로그(시안 «이슈 로그 · 문제에서 도구 기록과 원문으로»): 문제 줄을 고르면 그 시점의 도구 기록이,
/// 도구 줄을 고르면 그 호출의 원문이 옆에 보인다. 리뷰 지적 · 판정 줄은 «오판»으로 표시할 수 있다.

DateTime? _at(Map<String, dynamic> r) => DateTime.tryParse('${r['at'] ?? ''}');

/// 문제가 난 시각 앞 [before] 줄과 뒤 [after] 줄의 도구 기록에, 같은 구간의 실행기 진행 기록(QA · 합치기 등)을 끼워 넣는다.
/// [tools] 는 시작 · 끝을 합친 줄(mergeTools)이다. 문제 시각 이하의 마지막 줄에 focus 를 단다.
List<Map<String, dynamic>> nearProblem(Map<String, dynamic> problem, List<Map<String, dynamic>> tools, List<Map<String, dynamic>> progress,
    {int before = 12, int after = 3}) {
  final t = _at(problem);
  final timed = [for (final r in tools) if (_at(r) != null) r]..sort((a, b) => _at(a)!.compareTo(_at(b)!));
  final List<Map<String, dynamic>> picked;
  if (t == null) {
    picked = timed.take(before + after).toList();
  } else {
    final upto = [for (final r in timed) if (!_at(r)!.isAfter(t)) r];
    picked = [...upto.skip(upto.length > before ? upto.length - before : 0), ...timed.where((r) => _at(r)!.isAfter(t)).take(after)];
  }
  final rows = <Map<String, dynamic>>[
    for (final r in picked)
      {'at': r['at'], 'role': stageLabel(r['step'] as String?), 'tool': '${r['tool'] ?? ''}${r['ok'] == false ? ' 실패' : ''}', 'target': r['target'] ?? '',
       'sec': r['sec'], 'ok': r['ok'], 'call': r['call'], 'transcript_line': r['transcript_line'], 'runner': false, 'step': r['step']},
  ];
  final starts = [for (final r in rows) _at(r)!, ?t];
  if (starts.isNotEmpty) {
    final from = starts.reduce((a, b) => a.isBefore(b) ? a : b);
    final to = starts.reduce((a, b) => a.isAfter(b) ? a : b);
    for (final p in progress) {
      final at = _at(p);
      if (at == null || at.isBefore(from) || at.isAfter(to)) continue;
      final note = '${p['note'] ?? ''}'.split('\n').first;
      rows.add({'at': p['at'], 'role': '실행기', 'tool': '${stageLabel(p['step'] as String?)}${p['ok'] == false ? ' 실패' : ''}',
                'target': note.isEmpty ? (p['ok'] == true ? '통과' : '') : (note.length > 120 ? '${note.substring(0, 120)}…' : note),
                'ok': p['ok'], 'runner': true, 'step': p['step'], 'attempt': p['attempt']});
    }
  }
  final order = {for (var i = 0; i < rows.length; i++) rows[i]: i};
  rows.sort((a, b) {
    final c = _at(a)!.compareTo(_at(b)!);
    if (c != 0) return c;
    final r = (a['runner'] == true ? 1 : 0) - (b['runner'] == true ? 1 : 0);
    return r != 0 ? r : order[a]! - order[b]!;
  });
  if (t != null) {
    final focus = rows.lastIndexWhere((r) => !_at(r)!.isAfter(t));
    if (focus >= 0) rows[focus] = {...rows[focus], 'focus': true};
  }
  return rows;
}

/// 화면 대조(look) 단계의 지적인가. 실행기가 그 시도에 찍은 그림이 남아 있다
bool isLook(Map<String, dynamic> row) => row['step'] == 'look' || '${row['kind'] ?? ''}'.startsWith('look');

String _clock(Object? at) {
  final t = DateTime.tryParse('${at ?? ''}');
  if (t == null) return '';
  String two(int v) => v.toString().padLeft(2, '0');
  return '${two(t.hour)}:${two(t.minute)}:${two(t.second)}';
}

/// 문제 탭: 문제 목록 → 그 시점의 도구 기록 → 원문(또는 찍은 그림)
class ProblemLogs extends StatefulWidget {
  const ProblemLogs({super.key, required this.ctrl, required this.jobId, required this.problems, required this.tools, required this.progress, required this.onOpenCall});

  final AutomationController ctrl;
  final String jobId;
  final List<Map<String, dynamic>> problems, tools, progress;
  final void Function(int call) onOpenCall;

  @override
  State<ProblemLogs> createState() => _ProblemLogsState();
}

class _ProblemLogsState extends State<ProblemLogs> {
  int _picked = 0;
  int? _call;     // 사람이 도구 줄을 눌러 고른 호출
  int? _line;
  String _role = '';

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    if (widget.problems.isEmpty) return Center(child: Text('기록된 문제가 없어요', style: TextStyle(color: c.muted)));
    final picked = _picked < widget.problems.length ? _picked : 0;
    final problem = widget.problems[picked];
    final near = nearProblem(problem, widget.tools, widget.progress);
    final roles = {for (final r in near) r['role'] as String};
    final shown = _role.isEmpty || !roles.contains(_role) ? near : near.where((r) => r['role'] == _role).toList();
    final auto = _defaultCall(problem, near);
    final call = _call ?? auto?.$1;
    final line = _call != null ? _line : auto?.$2;
    final look = isLook(problem) && _call == null;
    return Padding(
      padding: const EdgeInsets.fromLTRB(28, 14, 28, 12),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          ConstrainedBox(
            constraints: const BoxConstraints(maxHeight: 210),
            child: _ProblemTable(
              rows: widget.problems,
              picked: picked,
              onPick: (i) => setState(() {
                _picked = i;
                _call = null;
                _line = null;
              }),
              onMisjudge: (i) => unawaited(_misjudge(context, widget.problems[i])),
            ),
          ),
          const SizedBox(height: 12),
          Expanded(
            child: LayoutBuilder(builder: (context, size) {
              final left = _NearTools(
                rows: shown,
                roles: roles.toList(),
                role: roles.contains(_role) ? _role : '',
                onRole: (v) => setState(() => _role = v),
                onPick: (r) {
                  if (r['call'] is num) setState(() {
                      _call = (r['call'] as num).toInt();
                      _line = (r['transcript_line'] as num?)?.toInt();
                    });
                },
              );
              final right = look
                  ? ShotsPanel(key: ValueKey('shots-${widget.jobId}-${problem['attempt']}'), ctrl: widget.ctrl, jobId: widget.jobId, attempt: (problem['attempt'] as num?)?.toInt() ?? 0)
                  : RawPanel(key: ValueKey('raw-${widget.jobId}-$call-$line'), ctrl: widget.ctrl, jobId: widget.jobId, call: call, line: line, onOpenCall: widget.onOpenCall);
              if (size.maxWidth < 760) {
                return ListView(children: [SizedBox(height: 360, child: left), const SizedBox(height: 12), SizedBox(height: 320, child: right)]);
              }
              return Row(crossAxisAlignment: CrossAxisAlignment.stretch, children: [Expanded(flex: 3, child: left), const SizedBox(width: 12), Expanded(flex: 2, child: right)]);
            }),
          ),
          const SizedBox(height: 10),
          Text('판정이나 리뷰가 틀렸으면 문제 줄에서 «오판 표시»를 누릅니다. 기록은 고치지 않고 표시만 덧붙입니다.', style: TextStyle(fontSize: 12.5, color: softText(context))),
        ],
      ),
    );
  }

  /// 문제에 호출 번호가 있으면 그 호출, 없으면 문제 시각 직전의 도구 호출
  (int, int?)? _defaultCall(Map<String, dynamic> problem, List<Map<String, dynamic>> near) {
    if (problem['call'] is num) {
      final call = (problem['call'] as num).toInt();
      final row = near.lastWhere((r) => r['call'] == call && r['focus'] != true, orElse: () => const {});
      return (call, (row['transcript_line'] as num?)?.toInt());
    }
    final focus = near.indexWhere((r) => r['focus'] == true);
    for (var i = focus < 0 ? near.length - 1 : focus; i >= 0; i--) {
      if (near[i]['call'] is num) return ((near[i]['call'] as num).toInt(), (near[i]['transcript_line'] as num?)?.toInt());
    }
    return null;
  }

  Future<void> _misjudge(BuildContext context, Map<String, dynamic> problem) async {
    final note = TextEditingController();
    final ok = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text('오판으로 표시 · ${problemWord(problem['kind'] as String?)}'),
        content: SizedBox(
          width: 480,
          child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Text('${problem['summary'] ?? ''}', maxLines: 4, overflow: TextOverflow.ellipsis, style: TextStyle(fontSize: 13, color: softText(context))),
            const SizedBox(height: 10),
            TextField(
              key: const Key('misjudge-note'),
              controller: note,
              minLines: 2,
              maxLines: 4,
              decoration: const InputDecoration(hintText: '왜 틀렸는지(선택)', border: OutlineInputBorder()),
            ),
            const SizedBox(height: 8),
            Text('기록은 고치지 않고 표시를 덧붙여요. 기록 탭의 역할 · 모델 표에서 셉니다.', style: TextStyle(fontSize: 12.5, color: softText(context))),
          ]),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context, false), child: const Text('취소')),
          FilledButton(onPressed: () => Navigator.pop(context, true), child: const Text('오판으로 표시')),
        ],
      ),
    );
    final text = note.text.trim();
    note.dispose();
    if (ok != true || !context.mounted) return;
    try {
      await widget.ctrl.markMisjudged(widget.jobId, (problem['n'] as num?)?.toInt() ?? widget.problems.indexOf(problem), text);
    } on HostException catch (e) {
      if (context.mounted) ScaffoldMessenger.maybeOf(context)?.showSnackBar(SnackBar(content: Text('오판을 표시하지 못했어요: ${e.message}')));
    }
  }
}

class _ProblemTable extends StatelessWidget {
  const _ProblemTable({required this.rows, required this.picked, required this.onPick, required this.onMisjudge});

  final List<Map<String, dynamic>> rows;
  final int picked;
  final ValueChanged<int> onPick, onMisjudge;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    Widget line(List<Widget> cells) => Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
          SizedBox(width: 150, child: cells[0]),
          const SizedBox(width: 10),
          SizedBox(width: 56, child: cells[1]),
          const SizedBox(width: 10),
          Expanded(child: cells[2]),
          const SizedBox(width: 10),
          SizedBox(width: 92, child: cells[3]),
          const SizedBox(width: 10),
          SizedBox(width: 92, child: cells[4]),
        ]);
    Text head(String s) => Text(s, style: TextStyle(fontSize: 12, fontWeight: FontWeight.w700, color: softText(context)));
    return Container(
      decoration: BoxDecoration(color: c.card, border: Border.all(color: c.border), borderRadius: BorderRadius.circular(12)),
      clipBehavior: Clip.antiAlias,
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Container(
            padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
            decoration: BoxDecoration(border: Border(bottom: BorderSide(color: c.border))),
            child: line([head('종류'), head('시도'), head('내용'), head('처리'), head('')]),
          ),
          Flexible(
            child: ListView.builder(
              shrinkWrap: true,
              itemCount: rows.length,
              itemBuilder: (context, i) {
                final r = rows[i];
                final kind = r['kind'] as String?;
                final summary = '${r['summary'] ?? ''}';
                final marked = r['misjudged'] == true;
                return Material(
                  color: i == picked ? Tone.warn(context).bg : Colors.transparent,
                  child: InkWell(
                    key: Key('problem-$i'),
                    onTap: () => onPick(i),
                    child: Container(
                      padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
                      decoration: BoxDecoration(border: i == rows.length - 1 ? null : Border(bottom: BorderSide(color: c.border))),
                      child: line([
                        Text(problemWord(kind), style: TextStyle(fontSize: 13, fontWeight: FontWeight.w700, color: c.text)),
                        Text('${r['attempt'] ?? 0}', style: TextStyle(fontSize: 13, color: c.text)),
                        // 지적과 판정 글은 줄이지 않는다. 고른 줄만 다 펼치고, 나머지는 두 줄로 보인다
                        Text(summary, maxLines: i == picked ? null : 2, overflow: i == picked ? null : TextOverflow.ellipsis, style: TextStyle(fontSize: 13, color: c.text)),
                        Text('${(r['handled'] as String? ?? '').isEmpty ? '—' : r['handled']}', style: TextStyle(fontSize: 13, color: c.text)),
                        if (marked)
                          Align(alignment: Alignment.centerLeft, child: Pill(text: '오판 표시함', tone: Tone.bad(context), round: false))
                        else if (markableKinds.contains(kind))
                          Align(alignment: Alignment.centerLeft, child: LinkText('오판 표시', key: Key('misjudge-$i'), size: 12.5, onTap: () => onMisjudge(i)))
                        else
                          const SizedBox.shrink(),
                      ]),
                    ),
                  ),
                );
              },
            ),
          ),
        ],
      ),
    );
  }
}

class _NearTools extends StatelessWidget {
  const _NearTools({required this.rows, required this.roles, required this.role, required this.onRole, required this.onPick});

  final List<Map<String, dynamic>> rows;
  final List<String> roles;
  final String role;
  final ValueChanged<String> onRole;
  final ValueChanged<Map<String, dynamic>> onPick;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    Widget line(List<Widget> cells) => Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
          SizedBox(width: 64, child: cells[0]),
          const SizedBox(width: 10),
          SizedBox(width: 72, child: cells[1]),
          const SizedBox(width: 10),
          SizedBox(width: 88, child: cells[2]),
          const SizedBox(width: 10),
          Expanded(child: cells[3]),
          const SizedBox(width: 10),
          SizedBox(width: 62, child: cells[4]),
        ]);
    Text head(String s) => Text(s, style: TextStyle(fontSize: 12, fontWeight: FontWeight.w700, color: softText(context)));
    Text cell(String s, {bool code = false}) =>
        Text(s, maxLines: 2, overflow: TextOverflow.ellipsis, style: TextStyle(fontSize: code ? 12.5 : 13, color: c.text, fontFamily: code ? mono : null, fontFamilyFallback: monoFallback));
    return Container(
      decoration: BoxDecoration(color: c.card, border: Border.all(color: c.border), borderRadius: BorderRadius.circular(12)),
      clipBehavior: Clip.antiAlias,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(14, 10, 14, 10),
            child: Row(children: [
              Expanded(child: Text('그 시점의 도구 기록', style: TextStyle(fontSize: 14, fontWeight: FontWeight.w800, color: c.text))),
              Text('역할', style: TextStyle(fontSize: 12.5, color: c.text)),
              const SizedBox(width: 6),
              SmallSelect<String>(key: const Key('near-role'), height: 30, value: role, items: {'': '전체', for (final r in roles) r: r}, onChanged: onRole),
            ]),
          ),
          Container(
            padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 8),
            decoration: BoxDecoration(border: Border(top: BorderSide(color: c.border), bottom: BorderSide(color: c.border))),
            child: line([head('시각'), head('역할'), head('도구'), head('대상'), head('시간')]),
          ),
          Expanded(
            child: rows.isEmpty
                ? Center(child: Text('그 시각 근처의 도구 기록이 없어요', style: TextStyle(fontSize: 13, color: softText(context))))
                : ListView.builder(
                    key: const Key('near-tools'),
                    itemCount: rows.length,
                    itemBuilder: (context, i) {
                      final r = rows[i];
                      final failed = r['ok'] == false;
                      final bg = failed && r['runner'] != true
                          ? Tone.bad(context).bg
                          : (r['focus'] == true || (failed && r['runner'] == true))
                              ? Tone.warn(context).bg
                              : Colors.transparent;
                      final sec = r['sec'] as num?;
                      return Material(
                        color: bg,
                        child: InkWell(
                          onTap: r['call'] is num ? () => onPick(r) : null,
                          child: Container(
                            padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 8),
                            decoration: BoxDecoration(border: i == rows.length - 1 ? null : Border(bottom: BorderSide(color: c.border))),
                            child: line([
                              cell(_clock(r['at'])),
                              cell('${r['role']}'),
                              cell('${r['tool']}'),
                              cell('${r['target']}', code: r['runner'] != true),
                              cell(sec == null ? '—' : '${sec < 10 ? sec.toStringAsFixed(1) : sec.round()}초'),
                            ]),
                          ),
                        ),
                      );
                    },
                  ),
          ),
        ],
      ),
    );
  }
}

Color _panelBg(BuildContext context) => Theme.of(context).brightness == Brightness.dark ? const Color(0xFF101418) : const Color(0xFF14233A);
const _panelText = Color(0xFFE8ECF2);
const _panelLink = Color(0xFFBFD3EC);

/// 고른 호출의 CLI 원문 일부. 도구 줄의 원문 줄 번호 근처를 보인다
class RawPanel extends StatefulWidget {
  const RawPanel({super.key, required this.ctrl, required this.jobId, required this.call, required this.line, required this.onOpenCall});

  final AutomationController ctrl;
  final String jobId;
  final int? call, line;
  final void Function(int call) onOpenCall;

  @override
  State<RawPanel> createState() => _RawPanelState();
}

class _RawPanelState extends State<RawPanel> {
  Future<Map<String, dynamic>>? _text;

  @override
  void initState() {
    super.initState();
    final call = widget.call;
    if (call != null) _text = widget.ctrl.callText(widget.jobId, call, 'transcript');
  }

  @override
  Widget build(BuildContext context) {
    final call = widget.call;
    final style = const TextStyle(fontFamily: mono, fontFamilyFallback: monoFallback, fontSize: 12, height: 1.55, color: _panelText);
    return Container(
      key: const Key('raw-panel'),
      padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 12),
      decoration: BoxDecoration(color: _panelBg(context), borderRadius: BorderRadius.circular(12)),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(children: [
            Expanded(
              child: Text(call == null ? '원문' : '원문 · 호출 #$call', style: const TextStyle(fontSize: 14, fontWeight: FontWeight.w800, color: _panelText)),
            ),
            const Text('비밀값 가림 · 이 PC 에만 있음', style: TextStyle(fontSize: 12, color: _panelText)),
          ]),
          const SizedBox(height: 8),
          Expanded(
            child: call == null
                ? Text('이 문제에 이어진 호출이 없어요. 왼쪽 도구 줄을 누르면 그 호출의 원문을 봅니다.', style: style)
                : FutureBuilder<Map<String, dynamic>>(
                    future: _text,
                    builder: (context, snap) {
                      if (snap.hasError) return Text('이 호출의 원문이 없어요', style: style);
                      if (!snap.hasData) return Text('읽는 중이에요', style: style);
                      final data = snap.data!;
                      if (data['hidden'] == true) return Text('인수 시험이 든 호출이에요. 끝난 뒤 공개돼요.', style: style);
                      final lines = '${data['text'] ?? ''}'.split('\n');
                      final from = ((widget.line ?? 0) - 2).clamp(0, lines.length);
                      final part = lines.skip(from).take(16).where((l) => l.trim().isNotEmpty).map(readableLine).join('\n');
                      return SingleChildScrollView(child: SelectableText(part.isEmpty ? '(빈 원문)' : part, style: style));
                    },
                  ),
          ),
          if (call != null) ...[
            const SizedBox(height: 8),
            Align(
              alignment: Alignment.centerLeft,
              child: InkWell(
                onTap: () => widget.onOpenCall(call),
                child: const Text('호출 전체 보기',
                    style: TextStyle(fontSize: 13, fontWeight: FontWeight.w700, color: _panelLink, decoration: TextDecoration.underline, decorationColor: _panelLink)),
              ),
            ),
          ],
        ],
      ),
    );
  }
}

/// 화면 대조 단계가 그 시도에 찍은 그림과 판정 글(실행기 `look` 단계, 11/08)
class ShotsPanel extends StatefulWidget {
  const ShotsPanel({super.key, required this.ctrl, required this.jobId, required this.attempt});

  final AutomationController ctrl;
  final String jobId;
  final int attempt;

  @override
  State<ShotsPanel> createState() => _ShotsPanelState();
}

class _ShotsPanelState extends State<ShotsPanel> {
  late final Future<Map<String, dynamic>> _list = widget.ctrl.shots(widget.jobId, widget.attempt);

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    return Container(
      key: const Key('shots-panel'),
      padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 12),
      decoration: BoxDecoration(color: c.card, border: Border.all(color: c.border), borderRadius: BorderRadius.circular(12)),
      child: FutureBuilder<Map<String, dynamic>>(
        future: _list,
        builder: (context, snap) {
          final data = snap.data;
          final files = ((data?['files'] as List?) ?? const []).cast<String>();
          final verdict = data?['verdict'] as String?;
          return Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Text('찍은 그림 · 시도 ${widget.attempt}', style: TextStyle(fontSize: 14, fontWeight: FontWeight.w800, color: c.text)),
              const SizedBox(height: 4),
              Text('실행기가 깨끗한 폴더에서 촬영 시험을 돌려 찍은 그림이에요. 누르면 크게 봅니다.', style: TextStyle(fontSize: 12.5, color: softText(context))),
              const SizedBox(height: 8),
              Expanded(
                child: snap.hasError
                    ? Text('그림 목록을 읽지 못했어요', style: TextStyle(color: c.muted))
                    : data == null
                        ? Text('읽는 중이에요', style: TextStyle(color: c.muted))
                        : ListView(children: [
                            if (files.isEmpty) Text('이 시도에 남은 그림이 없어요', style: TextStyle(fontSize: 13, color: c.muted)),
                            for (final name in files) _Shot(ctrl: widget.ctrl, jobId: widget.jobId, attempt: widget.attempt, name: name),
                            if (verdict != null && verdict.trim().isNotEmpty) ...[
                              const SizedBox(height: 8),
                              Text('판정 글', style: TextStyle(fontSize: 13, fontWeight: FontWeight.w800, color: c.text)),
                              const SizedBox(height: 4),
                              SelectableText(verdict, style: TextStyle(fontSize: 13, height: 1.55, color: c.text)),
                            ],
                          ]),
              ),
            ],
          );
        },
      ),
    );
  }
}

class _Shot extends StatefulWidget {
  const _Shot({required this.ctrl, required this.jobId, required this.attempt, required this.name});

  final AutomationController ctrl;
  final String jobId, name;
  final int attempt;

  @override
  State<_Shot> createState() => _ShotState();
}

class _ShotState extends State<_Shot> {
  late final Future<List<int>> _bytes = widget.ctrl.shot(widget.jobId, widget.attempt, widget.name);

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    return Padding(
      padding: const EdgeInsets.only(bottom: 10),
      child: FutureBuilder<List<int>>(
        future: _bytes,
        builder: (context, snap) {
          final bytes = snap.data;
          return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text(widget.name, style: TextStyle(fontSize: 12.5, fontFamily: mono, fontFamilyFallback: monoFallback, color: softText(context))),
            const SizedBox(height: 4),
            if (snap.hasError) Text('그림을 읽지 못했어요', style: TextStyle(fontSize: 13, color: c.muted)),
            if (bytes != null)
              InkWell(
                onTap: () => unawaited(showDialog<void>(
                  context: context,
                  builder: (context) => Dialog(child: InteractiveViewer(child: Image.memory(Uint8List.fromList(bytes)))),
                )),
                child: ClipRRect(
                  borderRadius: BorderRadius.circular(6),
                  child: Image.memory(Uint8List.fromList(bytes), fit: BoxFit.contain, height: 220, gaplessPlayback: true),
                ),
              ),
          ]);
        },
      ),
    );
  }
}

/// 진행 기록의 화면 대조 줄에서 그 시도의 그림을 연다
Future<void> showShots(BuildContext context, AutomationController ctrl, String jobId, int attempt) {
  return showDialog<void>(
    context: context,
    builder: (context) => Dialog(
      child: SizedBox(width: 760, height: 620, child: ShotsPanel(ctrl: ctrl, jobId: jobId, attempt: attempt)),
    ),
  );
}

/// CLI 원문 한 줄(stream-json)을 사람이 읽을 글로 줄인다. 모양을 모르면 그대로 둔다.
/// 전체 원문은 «호출 전체 보기»(원문 탭)에서 줄이지 않고 본다
String readableLine(String line) {
  Object? row;
  try {
    row = jsonDecode(line);
  } on FormatException {
    // 11/09 #23: 비밀값 가림이 «\t» 의 t 를 먹어 «\[가림]» 같은 깨진 이스케이프가 남는다. 홀로 남은 역슬래시를 글자로 보고 다시 읽는다
    try {
      row = jsonDecode(line.replaceAllMapped(RegExp(r'\\(.)'), (m) => '\\\\"/bfnrtu'.contains(m[1]!) ? m[0]! : '\\\\${m[1]}'));
    } on FormatException {
      return line.length > 300 ? '${line.substring(0, 300)}…' : line;
    }
  }
  if (row is! Map) return line;
  final type = row['type'];
  final message = row['message'];
  final content = message is Map ? message['content'] : null;
  String cut(Object? v) {
    final s = v is String ? v : jsonEncode(v);
    return s.length > 300 ? '${s.substring(0, 300)}…' : s;
  }

  // 11/09 실시험 3 #108: 도구 결과의 그림이 base64 글자로 찍혀 원문 칸을 덮었다
  String result(Object? v) {
    if (v is! List) return cut(v);
    return cut([
      for (final part in v)
        if (part is Map && part['type'] == 'image') '[그림]' else if (part is Map && part['type'] == 'text') '${part['text']}' else jsonEncode(part),
    ].join(' '));
  }

  if (type == 'rate_limit_event') {
    final info = row['rate_limit_info'];
    final window = {'five_hour': '5시간 창', 'seven_day': '7일 창'}[info is Map ? info['rateLimitType'] : null] ?? '사용 창';
    final used = info is Map && info['utilization'] is num ? ' ${((info['utilization'] as num) * 100).round()}% 사용' : '';
    final status = info is Map && info['status'] != 'allowed' ? ' · ${info['status']}' : '';
    return '사용 한도: $window$used$status';
  }
  if (content is List) {
    final parts = <String>[];
    for (final c in content) {
      if (c is! Map) continue;
      switch (c['type']) {
        case 'text':
          parts.add('${type == 'assistant' ? '답' : '글'}: ${cut(c['text'])}');
        case 'tool_use':
          parts.add('도구 ${c['name']}: ${cut(c['input'])}');
        case 'tool_result':
          parts.add('결과: ${result(c['content'])}');
        case 'thinking':
          parts.add('생각 중');
      }
    }
    if (parts.isNotEmpty) return parts.join('\n');
  }
  if (type == 'system') return '시스템: ${row['subtype'] ?? ''}';
  if (type == 'result') return '끝: ${row['subtype'] ?? ''}';
  return cut(line);
}
