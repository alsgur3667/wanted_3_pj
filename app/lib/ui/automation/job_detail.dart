import 'package:flutter/material.dart';

import '../../state/automation_controller.dart';
import '../theme.dart';
import 'stage_bar.dart';

const _mono = 'Consolas';

/// 이슈 자세히: 무슨 일이 있었는지 기록을 그대로 읽는다. 지적과 판정 글은 줄이지 않는다.
class JobDetail extends StatelessWidget {
  const JobDetail({super.key, required this.ctrl, required this.number, required this.title, required this.onBack});

  final AutomationController ctrl;
  final int number;
  final String title;
  final VoidCallback onBack;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final job = ctrl.job;
    final tools = mergeTools(ctrl.tools);
    final calls = ((job?['calls'] as List?) ?? const []).cast<Map<String, dynamic>>();
    final tokens = job?['tokens'] as Map<String, dynamic>?;
    final url = job?['url'] as String?;
    return DefaultTabController(
      length: 5,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(20, 16, 28, 0),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                TextButton.icon(onPressed: onBack, icon: const Icon(Icons.arrow_back, size: 16), label: const Text('자동화 작업으로 돌아가기')),
                Padding(
                  padding: const EdgeInsets.only(left: 8, top: 4),
                  child: Text('#$number $title', style: TextStyle(fontSize: 20, fontWeight: FontWeight.w800, color: c.text)),
                ),
                if (url != null)
                  Padding(
                    padding: const EdgeInsets.only(left: 8, top: 4),
                    child: SelectableText(url, style: TextStyle(fontSize: 13, color: c.accent)),
                  ),
                const SizedBox(height: 12),
                if (job != null)
                  Padding(
                    padding: const EdgeInsets.only(left: 8),
                    child: Wrap(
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
                  ),
              ],
            ),
          ),
          TabBar(
            isScrollable: true,
            tabAlignment: TabAlignment.start,
            tabs: [
              const Tab(text: '진행 기록'),
              Tab(text: '도구 ${tools.length}'),
              Tab(text: '문제 ${ctrl.problems.length}'),
              Tab(text: '호출 ${calls.length}'),
              const Tab(text: '성능'),
            ],
          ),
          Divider(height: 1, color: c.border),
          Expanded(
            child: job == null
                ? Center(child: Text('기록을 읽는 중이에요', style: TextStyle(color: c.muted)))
                : TabBarView(
                    children: [
                      _ProgressTab(rows: ((job['progress'] as List?) ?? const []).cast<Map<String, dynamic>>()),
                      _ToolsTab(rows: tools),
                      _ProblemsTab(rows: ctrl.problems),
                      _CallsTab(ctrl: ctrl, jobId: job['job'] as String, calls: calls),
                      _PerformanceTab(calls: calls),
                    ],
                  ),
          ),
        ],
      ),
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

class _ProgressTab extends StatelessWidget {
  const _ProgressTab({required this.rows});

  final List<Map<String, dynamic>> rows;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    return ListView.builder(
      padding: const EdgeInsets.all(20),
      itemCount: rows.length,
      itemBuilder: (context, i) {
        final r = rows[i];
        final note = r['note'] as String? ?? '';
        return Padding(
          padding: const EdgeInsets.only(bottom: 10),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              SizedBox(width: 70, child: Text(_clock(r['at']), style: TextStyle(fontSize: 12.5, color: c.muted, fontFamily: _mono))),
              SizedBox(width: 90, child: Text(stageLabel(r['step'] as String?), style: TextStyle(fontWeight: FontWeight.w700, color: r['ok'] == false ? c.danger : c.text))),
              SizedBox(width: 60, child: Text('시도 ${r['attempt'] ?? 0}', style: TextStyle(fontSize: 12.5, color: c.muted))),
              Expanded(child: SelectableText(note, style: TextStyle(color: c.text))),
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
            SizedBox(width: 70, child: Text(_clock(r['at']), style: TextStyle(fontSize: 12.5, color: c.muted, fontFamily: _mono))),
            SizedBox(width: 80, child: Text(stageLabel(r['step'] as String?), maxLines: 1, overflow: TextOverflow.ellipsis, style: TextStyle(fontSize: 13, color: c.muted))),
            SizedBox(width: 90, child: Text(r['tool'] as String? ?? '', style: TextStyle(fontWeight: FontWeight.w700, fontSize: 13, color: ok == false ? c.danger : c.text))),
            Expanded(child: Text(r['target'] as String? ?? '', maxLines: 1, overflow: TextOverflow.ellipsis, style: TextStyle(fontSize: 13, color: c.text, fontFamily: _mono))),
            SizedBox(width: 70, child: Text(r['sec'] == null ? (r['ended'] == true ? '' : '도는 중') : '${r['sec']}초', textAlign: TextAlign.right, style: TextStyle(fontSize: 12.5, color: c.muted))),
          ],
        );
      },
    );
  }
}

class _ProblemsTab extends StatelessWidget {
  const _ProblemsTab({required this.rows});

  final List<Map<String, dynamic>> rows;

  static const _words = {
    'test_fail': '프로젝트 시험 실패',
    'review_fix': '리뷰 지적',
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
  };

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    if (rows.isEmpty) return Center(child: Text('기록된 문제가 없어요', style: TextStyle(color: c.muted)));
    return ListView.builder(
      padding: const EdgeInsets.all(20),
      itemCount: rows.length,
      itemBuilder: (context, i) {
        final r = rows[i];
        final kind = r['kind'] as String? ?? '';
        return Padding(
          padding: const EdgeInsets.only(bottom: 14),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text('${_words[kind] ?? kind} · ${stageLabel(r['step'] as String?)} · 시도 ${r['attempt'] ?? 0}', style: TextStyle(fontWeight: FontWeight.w700, color: c.text)),
              const SizedBox(height: 3),
              SelectableText(r['summary'] as String? ?? '', style: TextStyle(color: c.text)),
            ],
          ),
        );
      },
    );
  }
}

/// 호출을 고르면 보낸 프롬프트와 CLI 원문을 본다
class _CallsTab extends StatefulWidget {
  const _CallsTab({required this.ctrl, required this.jobId, required this.calls});

  final AutomationController ctrl;
  final String jobId;
  final List<Map<String, dynamic>> calls;

  @override
  State<_CallsTab> createState() => _CallsTabState();
}

class _CallsTabState extends State<_CallsTab> {
  int? _call;
  String _kind = 'prompt';
  Future<Map<String, dynamic>>? _text;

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
          return Text(lines[i], style: TextStyle(fontFamily: _mono, fontSize: 12.5, color: c.text));
        },
      ),
    );
  }
}

class _PerformanceTab extends StatelessWidget {
  const _PerformanceTab({required this.calls});

  final List<Map<String, dynamic>> calls;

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
      padding: const EdgeInsets.all(20),
      child: DataTable(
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
      ),
    );
  }
}
