import 'package:flutter/material.dart';

import '../../state/office_controller.dart';
import '../../state/office_model.dart';
import '../theme.dart';

/// 그린 꺾쇠. up 이면 위로 뒤집는다.
class _Chevron extends StatelessWidget {
  const _Chevron({required this.color, this.up = false});
  final Color color;
  final bool up;

  @override
  Widget build(BuildContext context) => Transform.flip(
    flipY: up,
    child: CustomPaint(size: const Size(12, 12), painter: _ChevronPaint(color)),
  );
}

class _ChevronPaint extends CustomPainter {
  _ChevronPaint(this.color);
  final Color color;

  @override
  void paint(Canvas canvas, Size size) {
    final p = Paint()
      ..color = color
      ..strokeWidth = 1.6
      ..strokeCap = StrokeCap.round
      ..style = PaintingStyle.stroke;
    canvas.drawLine(Offset(2, size.height * 0.35), Offset(size.width / 2, size.height * 0.7), p);
    canvas.drawLine(Offset(size.width / 2, size.height * 0.7), Offset(size.width - 2, size.height * 0.35), p);
  }

  @override
  bool shouldRepaint(_ChevronPaint old) => old.color != color;
}

String _two(int n) => n.toString().padLeft(2, '0');

String _hm(DateTime t) => '${_two(t.hour)}:${_two(t.minute)}';

/// 시각 글자를 «M월 D일 HH:MM» 으로. 읽을 수 없으면 빈 글자.
String _when(String? raw) {
  final t = DateTime.tryParse(raw ?? '')?.toLocal();
  if (t == null) return '';
  return '${t.month}월 ${t.day}일 ${_hm(t)}';
}

String _stateWord(Object? s) => switch (s) {
  'queued' => '대기',
  'running' => '진행 중',
  'blocked' => '막힘',
  'waiting' => '확인 대기',
  'done' => '끝남',
  'skipped' => '건너뜀',
  _ => '대기',
};

BoxDecoration _box(AppColors c) => BoxDecoration(
  color: c.sidebar,
  borderRadius: BorderRadius.circular(10),
  border: Border.all(color: c.border),
);

/// 배치 B 칩 줄과 안내 문구: 사무실 아래 테두리 띠에 세션 칩, 그 아래 안내 글.
class OfficeChipRow extends StatelessWidget {
  const OfficeChipRow({super.key, required this.ctrl});
  final OfficeController ctrl;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final seats = ctrl.chipSeats;
    final lost = ctrl.hostConnected == OfficeHostState.disconnected;
    return Column(
      key: const Key('office-chip-row'),
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Container(
          padding: const EdgeInsets.all(12),
          decoration: _box(c),
          child: seats.isEmpty
              ? Text('표시할 세션이 없습니다.', style: TextStyle(fontSize: 12, color: c.muted))
              : Wrap(
                  spacing: 8,
                  runSpacing: 8,
                  children: [
                    for (final s in seats)
                      GestureDetector(
                        key: Key('office-chip-${s.sessionKey}'),
                        behavior: HitTestBehavior.opaque,
                        onTap: () => ctrl.selectKey(s.sessionKey),
                        child: Container(
                          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
                          decoration: BoxDecoration(
                            borderRadius: BorderRadius.circular(8),
                            border: Border.all(color: const Color(0xFF3B8EE0)),
                          ),
                          child: Text(
                            '${s.number != null ? '#${s.number} ' : ''}${s.status.label}',
                            style: TextStyle(fontSize: 12, color: c.text),
                          ),
                        ),
                      ),
                  ],
                ),
        ),
        const SizedBox(height: 8),
        Text(
          '장면은 관측한 기록을 표현합니다. 작업의 인과관계나 프로세스 제어 권한을 뜻하지 않습니다.',
          style: TextStyle(fontSize: 12, color: c.muted),
        ),
        if (lost) ...[
          const SizedBox(height: 4),
          Text(
            '연결 원본을 읽지 못했습니다. 마지막 관측은 오래되었을 수 있습니다.',
            key: const Key('office-chip-host-note'),
            style: TextStyle(fontSize: 12, color: c.muted),
          ),
        ],
      ],
    );
  }
}

/// 배치 B «연결 프로젝트 운영 상태».
class OfficeOpsPanel extends StatefulWidget {
  const OfficeOpsPanel({super.key, required this.ctrl});
  final OfficeController ctrl;

  @override
  State<OfficeOpsPanel> createState() => _OfficeOpsPanelState();
}

class _OfficeOpsPanelState extends State<OfficeOpsPanel> {
  bool _folded = false;

  Future<void> _report() async {
    String text;
    try {
      text = await widget.ctrl.reportText() ?? '보고할 실행이 없습니다.';
    } on Object {
      text = '보고서를 읽지 못했어요.';
    }
    if (!mounted) return;
    await showDialog<void>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('일일 보고'),
        content: SingleChildScrollView(child: SelectableText(text)),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(ctx).pop(),
            child: const Text('닫기'),
          ),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final ctrl = widget.ctrl;
    final auto = ctrl.auto;
    final host = ctrl.hostConnected;
    final seen = ctrl.hostLastSeen;
    final run = auto.run;
    final chunks = ((auto.direction?['chunks'] as List?) ?? const []).whereType<Map>().toList();
    final doneChunks = chunks.where((x) => x['result'] != null).length;
    final parts = [
      ctrl.directionTitle ?? '지금 실행',
      if (chunks.isNotEmpty) '덩어리 $doneChunks/${chunks.length}',
      run != null && run['alive'] == true ? '실행 중' : '멈춤',
    ];
    return Container(
      key: const Key('office-ops-panel'),
      decoration: _box(c),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Padding(
            padding: const EdgeInsets.all(16),
            child: Row(
              children: [
                Expanded(
                  child: Text(
                    '연결 프로젝트 운영 상태',
                    style: TextStyle(fontSize: 16, fontWeight: FontWeight.w800, color: c.text),
                  ),
                ),
                GestureDetector(
                  key: const Key('office-ops-fold'),
                  behavior: HitTestBehavior.opaque,
                  onTap: () => setState(() => _folded = !_folded),
                  child: Container(
                    padding: const EdgeInsets.all(8),
                    decoration: BoxDecoration(
                      borderRadius: BorderRadius.circular(6),
                      border: Border.all(color: c.border),
                    ),
                    child: _Chevron(color: c.muted, up: _folded),
                  ),
                ),
              ],
            ),
          ),
          if (!_folded) ...[
            Divider(height: 1, thickness: 1, color: c.border),
            Padding(
              padding: const EdgeInsets.all(20),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Text(
                    switch (host) {
                      OfficeHostState.connected => '연결됨 · 마지막 관측: ${seen == null ? '' : _hm(seen)}',
                      OfficeHostState.disconnected => '연결 끊김 · 호스트에 연결하지 못했습니다. 연결을 확인하세요.',
                      OfficeHostState.checking => '연결 확인 중 · 호스트를 읽고 있습니다.',
                    },
                    key: const Key('office-ops-host'),
                    style: TextStyle(
                      fontSize: 13,
                      color: host == OfficeHostState.connected ? c.text : c.muted,
                    ),
                  ),
                  const SizedBox(height: 10),
                  Text(
                    parts.join(' · '),
                    key: const Key('office-ops-run'),
                    style: TextStyle(fontSize: 13, color: c.muted),
                  ),
                  const SizedBox(height: 12),
                  Align(
                    alignment: Alignment.centerLeft,
                    child: OutlinedButton(
                      key: const Key('office-ops-report'),
                      onPressed: _report,
                      child: const Text('일일 보고 목록'),
                    ),
                  ),
                ],
              ),
            ),
          ],
        ],
      ),
    );
  }
}

/// 배치 B «작업 이력과 상세».
class OfficeHistoryPanel extends StatelessWidget {
  const OfficeHistoryPanel({super.key, required this.ctrl, this.onOpenIssue});
  final OfficeController ctrl;
  final void Function(int number, String job, String title)? onOpenIssue;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final src = ctrl.historySource;
    return Container(
      key: const Key('office-history-panel'),
      decoration: _box(c),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Padding(
            padding: const EdgeInsets.all(16),
            child: Row(
              children: [
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        '작업 이력과 상세',
                        style: TextStyle(fontSize: 16, fontWeight: FontWeight.w800, color: c.text),
                      ),
                      const SizedBox(height: 4),
                      Text(
                        '요약을 읽고, 필요한 기록만 따로 엽니다.',
                        style: TextStyle(fontSize: 13, color: c.muted),
                      ),
                    ],
                  ),
                ),
                OutlinedButton(
                  key: const Key('office-history-refresh'),
                  onPressed: ctrl.refreshAll,
                  child: const Text('전체 새로고침'),
                ),
                const SizedBox(width: 10),
                PopupMenuButton<OfficeHistorySource>(
                  key: const Key('office-history-source'),
                  tooltip: '',
                  color: c.card,
                  padding: EdgeInsets.zero,
                  onSelected: ctrl.setHistorySource,
                  itemBuilder: (_) => [
                    for (final e in const [
                      (OfficeHistorySource.current, '지금 실행'),
                      (OfficeHistorySource.directions, '최근 방향'),
                    ])
                      PopupMenuItem<OfficeHistorySource>(
                        value: e.$1,
                        child: Text(e.$2, style: TextStyle(fontSize: 13, color: c.text)),
                      ),
                  ],
                  child: Container(
                    padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 8),
                    decoration: BoxDecoration(
                      borderRadius: BorderRadius.circular(6),
                      border: Border.all(color: c.border),
                    ),
                    child: Row(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        Text(
                          src == OfficeHistorySource.current ? '지금 실행' : '최근 방향',
                          style: TextStyle(fontSize: 13, color: c.text),
                        ),
                        const SizedBox(width: 8),
                        _Chevron(color: c.muted),
                      ],
                    ),
                  ),
                ),
              ],
            ),
          ),
          Divider(height: 1, thickness: 1, color: c.border),
          ConstrainedBox(
            constraints: const BoxConstraints(minHeight: 320),
            child: IntrinsicHeight(
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Expanded(child: _col(c, '실행 목록', _runs(c))),
                  VerticalDivider(width: 1, thickness: 1, color: c.border),
                  Expanded(child: _col(c, '선택한 실행의 작업', _issues(c))),
                  VerticalDivider(width: 1, thickness: 1, color: c.border),
                  Expanded(child: _col(c, '상세', _detail(c))),
                ],
              ),
            ),
          ),
        ],
      ),
    );
  }

  Widget _col(AppColors c, String title, List<Widget> body) => Padding(
    padding: const EdgeInsets.all(14),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(title, style: TextStyle(fontSize: 13, fontWeight: FontWeight.w700, color: c.text)),
        const SizedBox(height: 10),
        ...body,
      ],
    ),
  );

  Widget _hint(AppColors c, String s) => Text(s, style: TextStyle(fontSize: 13, color: c.muted));

  List<Widget> _runs(AppColors c) {
    final runs = ctrl.historyRuns;
    if (runs.isEmpty) return [_hint(c, '실행 기록이 없습니다.')];
    return [
      for (var i = 0; i < runs.length; i++)
        GestureDetector(
          key: Key('office-history-run-$i'),
          behavior: HitTestBehavior.opaque,
          onTap: () => ctrl.selectRun(runs[i].id),
          child: Container(
            margin: const EdgeInsets.only(bottom: 8),
            padding: const EdgeInsets.all(10),
            decoration: BoxDecoration(
              color: ctrl.historyRunId == runs[i].id ? c.card : null,
              borderRadius: BorderRadius.circular(8),
              border: Border.all(color: c.border),
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  runs[i].title,
                  maxLines: 2,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(fontSize: 13, fontWeight: FontWeight.w600, color: c.text),
                ),
                const SizedBox(height: 4),
                Text(
                  [
                    _when(runs[i].at),
                    if (runs[i].issueCount != null) '이슈 ${runs[i].issueCount}개',
                  ].where((s) => s.isNotEmpty).join(' · '),
                  style: TextStyle(fontSize: 12, color: c.muted),
                ),
              ],
            ),
          ),
        ),
    ];
  }

  List<Widget> _issues(AppColors c) {
    if (ctrl.historyRunId == null) return [_hint(c, '실행을 선택해 주세요.')];
    final rows = ctrl.historyIssues;
    if (rows.isEmpty) return [_hint(c, '작업이 없습니다.')];
    return [
      for (var i = 0; i < rows.length; i++)
        GestureDetector(
          key: Key('office-history-issue-${rows[i]['number'] ?? 'x$i'}'),
          behavior: HitTestBehavior.opaque,
          onTap: () => ctrl.selectHistoryIssue(rows[i]),
          child: Container(
            margin: const EdgeInsets.only(bottom: 6),
            padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 8),
            decoration: BoxDecoration(
              color: identical(ctrl.historyIssue, rows[i]) ? c.card : null,
              borderRadius: BorderRadius.circular(8),
            ),
            child: Text(
              '${rows[i]['number'] == null ? '' : '#${rows[i]['number']} '}${rows[i]['title'] ?? ''} · ${_stateWord(rows[i]['state'])}',
              maxLines: 2,
              overflow: TextOverflow.ellipsis,
              style: TextStyle(fontSize: 13, color: c.text),
            ),
          ),
        ),
    ];
  }

  List<Widget> _detail(AppColors c) {
    final it = ctrl.historyIssue;
    if (it == null) return [_hint(c, '작업을 선택해 주세요.')];
    final job = ctrl.historyJob;
    final calls = (job?['calls'] as List?)?.length;
    final n = it['number'];
    final title = (it['title'] ?? '').toString();
    final jobId = it['job']?.toString();
    return [
      Text(
        '${n == null ? '' : '#$n '}$title',
        style: TextStyle(fontSize: 14, fontWeight: FontWeight.w700, color: c.text),
      ),
      const SizedBox(height: 6),
      _hint(c, _stateWord(it['state'])),
      if (job != null) ...[
        const SizedBox(height: 4),
        _hint(c, '시도 ${job['attempts'] ?? 0}회'),
        if (calls != null) _hint(c, '호출 $calls번'),
        _hint(c, '모델 시간 ${job['model_sec'] ?? 0}초'),
      ],
      const SizedBox(height: 12),
      if (n is int && jobId != null)
        Align(
          alignment: Alignment.centerLeft,
          child: OutlinedButton(
            key: const Key('office-history-open'),
            onPressed: () => onOpenIssue?.call(n, jobId, title),
            child: const Text('작업 이력 · 상세'),
          ),
        ),
    ];
  }
}
