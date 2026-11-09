import 'package:flutter/material.dart';

import '../../state/automation_controller.dart';
import '../theme.dart';
import 'job_logs.dart';
import 'marks.dart';
import 'review_view.dart' show showRetryDialog;
import 'stage_bar.dart';

const _mono = mono;

/// 이슈 자세히 · 로그(시안 «이슈 로그»): 무슨 일이 있었는지 기록을 그대로 읽는다. 지적과 판정 글은 줄이지 않는다.
/// 탭은 진행 기록 · 도구 · 문제 · 원문 · 성능이다. 문제가 있으면 문제 탭으로 열고, 문제 → 그 시점의 도구 기록 → 원문으로 이어진다.
class JobDetail extends StatefulWidget {
  const JobDetail({super.key, required this.ctrl, required this.number, required this.title, required this.onBack, this.backLabel = '자동화 작업으로 돌아가기'});

  final AutomationController ctrl;
  final int number;
  final String title;
  final VoidCallback onBack;
  final String backLabel;

  @override
  State<JobDetail> createState() => _JobDetailState();
}

class _JobDetailState extends State<JobDetail> with SingleTickerProviderStateMixin {
  TabController? _tabs;     // 기록을 처음 읽은 뒤 만든다. 문제가 있으면 문제 탭에서 연다(시안 «이슈 로그»)
  int? _focusCall;

  @override
  void dispose() {
    _tabs?.dispose();
    super.dispose();
  }

  void _openCall(int call) {
    setState(() => _focusCall = call);
    _tabs?.animateTo(3);
  }

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final ctrl = widget.ctrl;
    final job = ctrl.job;
    final tools = mergeTools(ctrl.tools);
    final calls = ((job?['calls'] as List?) ?? const []).cast<Map<String, dynamic>>();
    final progress = ((job?['progress'] as List?) ?? const []).cast<Map<String, dynamic>>();
    final tokens = job?['tokens'] as Map<String, dynamic>?;
    final url = job?['url'] as String?;
    final jobId = job?['job'] as String?;
    if (job != null && _tabs == null) {
      _tabs = TabController(length: 5, vsync: this, initialIndex: ctrl.problems.isNotEmpty ? 2 : 0);
    }
    final tabs = _tabs;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(28, 20, 28, 0),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              LinkText(widget.backLabel, onTap: widget.onBack),
              const SizedBox(height: 10),
              Row(
                children: [
                  Expanded(child: Text('#${widget.number} ${widget.title}', style: TextStyle(fontSize: 20, fontWeight: FontWeight.w800, color: c.text))),
                  if (jobId != null && job?['state'] != 'running')
                    OutlinedButton(
                      key: const Key('detail-retry'),
                      style: lineButton(context, height: 36),
                      onPressed: () => showRetryDialog(context, ctrl, jobId, '#${widget.number} ${widget.title}'),
                      child: const Text('요청 적어 다시 시도'),
                    ),
                ],
              ),
              const SizedBox(height: 8),
            ],
          ),
        ),
        if (tabs != null)
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 28),
            child: TabBar(
              controller: tabs,
              isScrollable: true,
              tabAlignment: TabAlignment.start,
              labelPadding: const EdgeInsets.symmetric(horizontal: 14),
              labelColor: c.text,
              unselectedLabelColor: softText(context),
              labelStyle: const TextStyle(fontSize: 13.5, fontWeight: FontWeight.w700),
              unselectedLabelStyle: const TextStyle(fontSize: 13.5, fontWeight: FontWeight.w700),
              indicatorColor: c.text,
              indicatorWeight: 3,
              indicatorSize: TabBarIndicatorSize.tab,
              dividerColor: c.border,
              tabs: [
                const Tab(text: '진행 기록', height: 38),
                Tab(text: '도구 ${tools.length}', height: 38),
                Tab(text: '문제 ${ctrl.problems.length}', height: 38),
                const Tab(text: '원문', height: 38),
                const Tab(text: '성능', height: 38),
              ],
            ),
          ),
        Expanded(
          child: job == null || jobId == null || tabs == null
              ? Center(child: Text('기록을 읽는 중이에요', style: TextStyle(color: c.muted)))
              : TabBarView(
                  controller: tabs,
                  children: [
                    _ProgressTab(rows: progress, onShots: (attempt) => showShots(context, ctrl, jobId, attempt)),
                    _ToolsTab(rows: tools),
                    ProblemLogs(ctrl: ctrl, jobId: jobId, problems: ctrl.problems, tools: tools, progress: progress, onOpenCall: _openCall),
                    _CallsTab(ctrl: ctrl, jobId: jobId, calls: calls, focus: _focusCall),
                    _PerformanceTab(
                      calls: calls,
                      summary: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Wrap(
                            spacing: 10,
                            runSpacing: 8,
                            children: [
                              _Stat(label: '시도', value: '${job['attempts'] ?? 0}'),
                              _Stat(label: '호출', value: '${job['calls_count'] ?? 0}'),
                              _Stat(label: '턴', value: '${job['turns'] ?? 0}'),
                              _Stat(label: '모델 시간', value: '${job['model_sec'] ?? 0}초'),
                              _Stat(label: '토큰', value: tokens == null ? '기록 없음' : '입력 ${tokens['input']} · 출력 ${tokens['output']}'),
                            ],
                          ),
                          if (url != null) ...[const SizedBox(height: 8), SelectableText(url, style: TextStyle(fontSize: 13, color: linkColor(context)))],
                        ],
                      ),
                    ),
                  ],
                ),
        ),
      ],
    );
  }
}

/// 도구 시작 · 끝 줄을 한 줄로 합친다. 끝이 없으면 아직 도는 중이다.
List<Map<String, dynamic>> mergeTools(List<Map<String, dynamic>> rows) {
  final out = <Map<String, dynamic>>[];
  final open = <Object?, int>{};
  for (final row in rows) {
    if (row['event'] == 'start') {
      open[row['id']] = out.length;
      out.add({...row});
    } else {
      final at = open.remove(row['id']);
      if (at != null) out[at] = {...out[at], 'sec': row['sec'], 'ok': row['ok'], 'result_chars': row['result_chars'], 'ended': true};
    }
  }
  return out;
}

String _clock(Object? at) {
  final t = DateTime.tryParse('${at ?? ''}');
  if (t == null) return '';
  String two(int v) => v.toString().padLeft(2, '0');
  return '${two(t.hour)}:${two(t.minute)}:${two(t.second)}';
}

class _Stat extends StatelessWidget {
  const _Stat({required this.label, required this.value});

  final String label, value;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
      decoration: BoxDecoration(color: c.card, border: Border.all(color: c.border), borderRadius: BorderRadius.circular(8)),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        mainAxisSize: MainAxisSize.min,
        children: [
          Text(label, style: TextStyle(fontSize: 12, color: c.muted)),
          Text(value, style: TextStyle(fontSize: 14.5, fontWeight: FontWeight.w700, color: c.text)),
        ],
      ),
    );
  }
}

/// 진행 기록. 11/09 실시험 3 #108: 지적 전문이 줄마다 펼쳐지고 다음 구현 줄에 같은 글이 또 나와 한 화면에 두세 줄만 보였다.
/// 긴 지적은 [_foldLines] 줄까지 접고, 앞 줄과 첫 줄이 같은 지적은 «시도 N · 단계 지적을 받아 다시 고쳤다» 한 줄로 쓴다(펼치면 전문)
class _ProgressTab extends StatefulWidget {
  const _ProgressTab({required this.rows, required this.onShots});

  final List<Map<String, dynamic>> rows;
  final void Function(int attempt) onShots;

  @override
  State<_ProgressTab> createState() => _ProgressTabState();
}

const _foldLines = 4;

class _ProgressTabState extends State<_ProgressTab> {
  final _open = <int>{};

  /// 앞 줄 가운데 첫 줄이 같은 지적이 있으면 «시도 N · 단계 …» 짧은 글
  String? _sameAs(int i) {
    final note = (widget.rows[i]['note'] as String? ?? '').trim();
    if (note.isEmpty) return null;
    final head = note.split('\n').first;
    for (var k = i - 1; k >= 0; k--) {
      if (widget.rows[k]['ok'] != false) continue;     // 지적이 처음 난 곳은 걸린 줄이다. 그 지적을 받아 고친 구현 줄은 출처가 아니다
      final before = (widget.rows[k]['note'] as String? ?? '').trim();
      if (before.isNotEmpty && before.split('\n').first == head) {
        final where = '시도 ${widget.rows[k]['attempt'] ?? 0} · ${stageLabel(widget.rows[k]['step'] as String?)}';
        return widget.rows[i]['step'] == 'implement' ? '$where 지적을 받아 다시 고쳤다' : '$where 지적과 같다';
      }
    }
    return null;
  }

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final rows = widget.rows;
    return ListView.builder(
      padding: const EdgeInsets.all(20),
      itemCount: rows.length,
      itemBuilder: (context, i) {
        final r = rows[i];
        final raw = (r['note'] as String? ?? '').trim();
        // 보고 줄의 글은 끝 상태 값(done · gave_up …)이다. 사람이 읽는 말로 바꾼다
        final note = r['step'] == 'submit' && raw.isNotEmpty ? '결과: ${issueMark(context, {'status': raw}).$1}' : raw;
        final same = _sameAs(i);
        final lines = note.split('\n');
        final open = _open.contains(i);
        final folds = same != null || lines.length > _foldLines;
        final shown = open ? note : (same ?? lines.take(_foldLines).join('\n'));
        return Padding(
          padding: const EdgeInsets.only(bottom: 10),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              SizedBox(width: 70, child: Text(_clock(r['at']), style: TextStyle(fontSize: 12.5, color: c.muted, fontFamily: _mono, fontFamilyFallback: monoFallback))),
              SizedBox(width: 90, child: Text(stageLabel(r['step'] as String?), style: TextStyle(fontWeight: FontWeight.w700, color: r['ok'] == false ? c.danger : c.text))),
              SizedBox(width: 60, child: Text('시도 ${r['attempt'] ?? 0}', style: TextStyle(fontSize: 12.5, color: c.muted))),
              Expanded(
                child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  SelectableText(shown, style: TextStyle(color: same != null && !open ? c.muted : c.text)),
                  if (folds)
                    TextButton(
                      key: Key('note-more-$i'),
                      style: TextButton.styleFrom(padding: EdgeInsets.zero, minimumSize: const Size(0, 28), tapTargetSize: MaterialTapTargetSize.shrinkWrap),
                      onPressed: () => setState(() => open ? _open.remove(i) : _open.add(i)),
                      child: Text(open ? '접기' : '펼치기'),
                    ),
                ]),
              ),
              if (r['step'] == 'look' && r['ok'] == false)
                TextButton(onPressed: () => widget.onShots(((r['attempt'] as num?) ?? 0).toInt()), child: const Text('찍은 그림 보기')),
            ],
          ),
        );
      },
    );
  }
}

class _ToolsTab extends StatelessWidget {
  const _ToolsTab({required this.rows});

  final List<Map<String, dynamic>> rows;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    if (rows.isEmpty) return Center(child: Text('아직 도구 기록이 없어요', style: TextStyle(color: c.muted)));
    return ListView.builder(
      padding: const EdgeInsets.all(20),
      itemCount: rows.length,
      itemExtent: 28,
      itemBuilder: (context, i) {
        final r = rows[i];
        final ok = r['ok'];
        return Row(
          children: [
            SizedBox(width: 70, child: Text(_clock(r['at']), style: TextStyle(fontSize: 12.5, color: c.muted, fontFamily: _mono, fontFamilyFallback: monoFallback))),
            SizedBox(width: 80, child: Text(stageLabel(r['step'] as String?), maxLines: 1, overflow: TextOverflow.ellipsis, style: TextStyle(fontSize: 13, color: c.muted))),
            SizedBox(width: 90, child: Text(r['tool'] as String? ?? '', style: TextStyle(fontWeight: FontWeight.w700, fontSize: 13, color: ok == false ? c.danger : c.text))),
            Expanded(child: Text(r['target'] as String? ?? '', maxLines: 1, overflow: TextOverflow.ellipsis, style: TextStyle(fontSize: 13, color: c.text, fontFamily: _mono, fontFamilyFallback: monoFallback))),
            SizedBox(width: 70, child: Text(r['sec'] == null ? (r['ended'] == true ? '' : '도는 중') : '${r['sec']}초', textAlign: TextAlign.right, style: TextStyle(fontSize: 12.5, color: c.muted))),
          ],
        );
      },
    );
  }
}

/// 호출을 고르면 보낸 프롬프트와 CLI 원문을 본다
class _CallsTab extends StatefulWidget {
  const _CallsTab({required this.ctrl, required this.jobId, required this.calls, this.focus});

  final AutomationController ctrl;
  final String jobId;
  final List<Map<String, dynamic>> calls;
  final int? focus;     // 로그의 «호출 전체 보기»로 고른 호출. CLI 원문으로 연다

  @override
  State<_CallsTab> createState() => _CallsTabState();
}

class _CallsTabState extends State<_CallsTab> {
  int? _call;
  String _kind = 'prompt';
  Future<Map<String, dynamic>>? _text;

  @override
  void initState() {
    super.initState();
    _follow();
  }

  @override
  void didUpdateWidget(_CallsTab old) {
    super.didUpdateWidget(old);
    if (old.focus != widget.focus) _follow();
  }

  void _follow() {
    if (widget.focus == null) return;
    _call = widget.focus;
    _kind = 'transcript';
    _load();
  }

  void _load() {
    final call = _call;
    if (call != null) _text = widget.ctrl.callText(widget.jobId, call, _kind);
  }

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    return Row(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        SizedBox(
          width: 250,
          child: ListView.builder(
            padding: const EdgeInsets.all(10),
            itemCount: widget.calls.length,
            itemBuilder: (context, i) {
              final r = widget.calls[i];
              final call = (r['call'] as num).toInt();
              return ListTile(
                dense: true,
                selected: call == _call,
                title: Text('#$call · ${stageLabel(r['step'] as String?)}', style: TextStyle(color: r['ok'] == false ? c.danger : c.text, fontWeight: FontWeight.w700)),
                subtitle: Text(
                  r['running'] == true ? '${r['requested'] ?? ''} · 도는 중' : '${r['requested'] ?? ''} · 턴 ${r['turns'] ?? '-'} · ${r['sec'] ?? '-'}초',
                  style: TextStyle(color: r['running'] == true ? c.accent : c.muted, fontSize: 12),
                ),
                onTap: () => setState(() {
                  _call = call;
                  _load();
                }),
              );
            },
          ),
        ),
        VerticalDivider(width: 1, color: c.border),
        Expanded(
          child: _call == null
              ? Center(child: Text('왼쪽에서 호출을 고르세요', style: TextStyle(color: c.muted)))
              : Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Padding(
                      padding: const EdgeInsets.all(10),
                      child: Row(
                        children: [
                          SegmentedButton<String>(
                            showSelectedIcon: false,
                            segments: const [
                              ButtonSegment(value: 'prompt', label: Text('보낸 프롬프트')),
                              ButtonSegment(value: 'transcript', label: Text('CLI 원문')),
                            ],
                            selected: {_kind},
                            onSelectionChanged: (s) => setState(() {
                              _kind = s.first;
                              _load();
                            }),
                          ),
                          const SizedBox(width: 12),
                          Expanded(child: Text('비밀값 가림 · 이 PC 에만 있어요', style: TextStyle(fontSize: 12.5, color: c.muted))),
                        ],
                      ),
                    ),
                    Expanded(
                      child: FutureBuilder<Map<String, dynamic>>(
                        future: _text,
                        builder: (context, snap) {
                          if (snap.hasError) return Center(child: Text('이 호출의 기록이 없어요', style: TextStyle(color: c.muted)));
                          if (!snap.hasData) return Center(child: Text('읽는 중이에요', style: TextStyle(color: c.muted)));
                          final data = snap.data!;
                          if (data['hidden'] == true) {
                            return Center(child: Text('인수 시험이 든 호출이에요. 끝난 뒤 공개돼요.', style: TextStyle(color: c.muted)));
                          }
                          return _TextLines(text: data['text'] as String? ?? '', truncated: data['truncated'] == true);
                        },
                      ),
                    ),
                  ],
                ),
        ),
      ],
    );
  }
}

/// 줄바꿈 없이 아주 긴 줄을 나눈다. 글자 하나로 그린 Text 는 길이에 따라 레이아웃이 수 초까지 멈춘다(20만 자 1.1초 · 200만 자 15.8초).
List<String> splitLongLines(String text, int width) {
  final out = <String>[];
  for (final line in text.split('\n')) {
    if (line.length <= width) {
      out.add(line);
      continue;
    }
    for (var i = 0; i < line.length; i += width) {
      out.add(line.substring(i, i + width > line.length ? line.length : i + width));
    }
  }
  return out;
}

/// 긴 글을 줄마다 나눠 보이는 곳만 그린다. 큰 원문에서 창이 멈추지 않게 하려는 것이다.
class _TextLines extends StatelessWidget {
  const _TextLines({required this.text, required this.truncated});

  final String text;
  final bool truncated;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final lines = splitLongLines(text, 2000);
    return SelectionArea(
      child: ListView.builder(
        padding: const EdgeInsets.fromLTRB(12, 0, 12, 16),
        itemCount: lines.length + (truncated ? 1 : 0),
        itemBuilder: (context, i) {
          if (i == lines.length) {
            return Padding(
              padding: const EdgeInsets.only(top: 10),
              child: Text('글이 길어 뒤를 잘랐어요. 전체는 이 PC 의 기록 폴더에 있어요.', style: TextStyle(color: c.danger, fontSize: 13)),
            );
          }
          return Text(lines[i], style: TextStyle(fontFamily: _mono, fontFamilyFallback: monoFallback, fontSize: 12.5, color: c.text));
        },
      ),
    );
  }
}

class _PerformanceTab extends StatelessWidget {
  const _PerformanceTab({required this.calls, required this.summary});

  final List<Map<String, dynamic>> calls;
  final Widget summary;     // 요약 숫자와 PR 주소. 시안 «이슈 로그»는 탭 위에 숫자를 두지 않는다

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final steps = <String, Map<String, num>>{};
    for (final r in calls) {
      final row = steps.putIfAbsent(r['step'] as String? ?? '', () => {'calls': 0, 'sec': 0, 'turns': 0, 'tokens': 0});
      row['calls'] = row['calls']! + 1;
      row['sec'] = row['sec']! + ((r['sec'] as num?) ?? 0);
      row['turns'] = row['turns']! + ((r['turns'] as num?) ?? 0);
      row['tokens'] = row['tokens']! + ((r['input_tokens'] as num?) ?? 0) + ((r['output_tokens'] as num?) ?? 0);
    }
    return SingleChildScrollView(
      padding: const EdgeInsets.fromLTRB(28, 16, 28, 20),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [summary, const SizedBox(height: 12), DataTable(
        columns: const [DataColumn(label: Text('단계')), DataColumn(label: Text('호출')), DataColumn(label: Text('시간(초)')), DataColumn(label: Text('턴')), DataColumn(label: Text('입출력 토큰'))],
        rows: [
          for (final e in steps.entries)
            DataRow(cells: [
              DataCell(Text(e.key, style: TextStyle(color: c.text))),
              DataCell(Text('${e.value['calls']}')),
              DataCell(Text('${e.value['sec']!.round()}')),
              DataCell(Text('${e.value['turns']}')),
              DataCell(Text('${e.value['tokens']}')),
            ]),
        ],
      )]),
    );
  }
}
