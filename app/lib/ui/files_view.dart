import 'package:flutter/material.dart';

import '../api/events.dart';
import '../api/host_client.dart';
import '../state/chat_controller.dart';
import 'cards/result_table.dart';
import 'home_view.dart' show fileHint;
import 'theme.dart';

/// 파일 정리 · 검색 화면: 다룰 폴더 → 내용 색인(OCR · PDF · 오피스) → 내용으로 찾기.
/// 대화 없이 버튼으로 쓴다. 색인은 미리보기(개수 · 예상 시간)를 보여 준 뒤 «색인 시작»을 눌러야 실행한다.
class FilesView extends StatefulWidget {
  const FilesView({super.key, required this.ctrl});

  final ChatController ctrl;

  @override
  State<FilesView> createState() => _FilesViewState();
}

class _FilesViewState extends State<FilesView> {
  final query = TextEditingController();
  String? status; // 색인 현황 한 줄
  String? folder; // 미리보기 · 색인 중인 폴더
  Map<String, dynamic>? preview;
  Map<String, dynamic>? report;
  Map<String, dynamic>? found;
  String? error;
  bool working = false;

  HostClient get client => widget.ctrl.local; // 파일 정리는 내 PC 호스트

  List<String> get roots {
    final agent = widget.ctrl.agents
        .where((a) => a['id'] == 'fileflow')
        .firstOrNull;
    return [
      for (final r
          in ((agent?['values'] as Map?)?['roots'] as List?) ?? const [])
        r as String,
    ];
  }

  @override
  void initState() {
    super.initState();
    _status();
  }

  @override
  void dispose() {
    query.dispose();
    super.dispose();
  }

  Future<void> _run(Future<void> Function() job) async {
    setState(() {
      working = true;
      error = null;
    });
    try {
      await job();
    } on HostException catch (e) {
      error = e.message;
    } on Exception catch (e) {
      error = '$e';
    }
    if (mounted) setState(() => working = false);
  }

  Future<void> _status() async {
    if (roots.isEmpty) return;
    try {
      final out = await client.runTool('fileflow', 'index_status', {});
      if (mounted) setState(() => status = out['summary'] as String?);
    } on Exception {
      // 설정 전이면 비워 둔다
    }
  }

  Future<void> _addFolder() => _run(() async {
    final picked = await client.pick('folder');
    if (picked.isEmpty) return;
    await client.saveSettings('fileflow', {
      'roots': {...roots, ...picked}.toList(),
    });
    await widget.ctrl.refreshAgents();
    await _status();
  });

  Future<void> _removeFolder(String path) => _run(() async {
    await client.saveSettings('fileflow', {
      'roots': roots.where((r) => r != path).toList(),
    });
    await widget.ctrl.refreshAgents();
  });

  Future<void> _preview(String path) => _run(() async {
    folder = path;
    report = null;
    preview = await client.runTool('fileflow', 'index_files', {
      'folder': path,
    }, preview: true);
  });

  Future<void> _index() => _run(() async {
    report = await client.runTool('fileflow', 'index_files', {
      'folder': folder,
    });
    preview = null;
    await _status();
  });

  Future<void> _search() => _run(() async {
    if (query.text.trim().isEmpty) return;
    found = await client.runTool('fileflow', 'search_content', {
      'query': query.text.trim(),
    });
  });

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    return Center(
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 820),
        child: ListView(
          padding: const EdgeInsets.all(32),
          children: [
            Row(
              children: [
                Expanded(
                  child: Text(
                    '파일 정리 · 검색',
                    style: TextStyle(
                      fontSize: 24,
                      fontWeight: FontWeight.w800,
                      color: c.text,
                    ),
                  ),
                ),
                OutlinedButton.icon(
                  onPressed: () => widget.ctrl.newPersonal(hint: fileHint),
                  icon: const Icon(Icons.chat_bubble_outline, size: 16),
                  label: const Text('매니저와 대화로 정리하기'),
                ),
              ],
            ),
            const SizedBox(height: 6),
            Text(
              '문서 · PDF · 캡처 이미지 속 글자(OCR)까지 읽어 두고, 내용으로 찾아요. 읽은 내용은 이 PC에만 저장돼요.',
              style: TextStyle(fontSize: 14, color: c.muted),
            ),
            if (error != null) ...[
              const SizedBox(height: 12),
              Text(error!, style: TextStyle(color: c.danger, fontSize: 13.5)),
            ],
            const SizedBox(height: 20),
            _Card(
              title: '다룰 폴더',
              trailing: TextButton.icon(
                onPressed: working ? null : _addFolder,
                icon: const Icon(Icons.create_new_folder_outlined, size: 18),
                label: const Text('폴더 추가'),
              ),
              child: roots.isEmpty
                  ? Text(
                      '아직 없어요. «폴더 추가»로 정리 · 검색할 폴더를 골라 주세요',
                      style: TextStyle(fontSize: 13.5, color: c.muted),
                    )
                  : Column(
                      children: [
                        for (final r in roots)
                          Padding(
                            padding: const EdgeInsets.symmetric(vertical: 4),
                            child: Row(
                              children: [
                                Icon(
                                  Icons.folder_outlined,
                                  size: 18,
                                  color: c.accent,
                                ),
                                const SizedBox(width: 8),
                                Expanded(
                                  child: Text(
                                    r,
                                    overflow: TextOverflow.ellipsis,
                                    style: TextStyle(
                                      fontSize: 13.5,
                                      color: c.text,
                                    ),
                                  ),
                                ),
                                TextButton(
                                  onPressed: working ? null : () => _preview(r),
                                  child: const Text('내용 읽기'),
                                ),
                                IconButton(
                                  tooltip: '목록에서 빼기(파일은 그대로)',
                                  visualDensity: VisualDensity.compact,
                                  onPressed: working
                                      ? null
                                      : () => _removeFolder(r),
                                  icon: Icon(
                                    Icons.close,
                                    size: 16,
                                    color: c.muted,
                                  ),
                                ),
                              ],
                            ),
                          ),
                      ],
                    ),
            ),
            const SizedBox(height: 16),
            _Card(
              title: '내용 색인 (OCR · PDF · 오피스)',
              trailing: status == null
                  ? null
                  : Text(
                      status!,
                      style: TextStyle(fontSize: 12.5, color: c.muted),
                    ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  if (preview == null && report == null && !working)
                    Text(
                      '폴더 옆 «내용 읽기»를 누르면 먼저 몇 개를 읽을지 · 얼마나 걸릴지 보여 줘요',
                      style: TextStyle(fontSize: 13.5, color: c.muted),
                    ),
                  if (working && folder != null && preview != null)
                    Row(
                      children: [
                        SizedBox(
                          width: 16,
                          height: 16,
                          child: CircularProgressIndicator(
                            strokeWidth: 2,
                            color: c.accent,
                          ),
                        ),
                        const SizedBox(width: 10),
                        Expanded(
                          child: Text(
                            '읽는 중… 이미지는 장당 3~5초 걸려요(처음 한 번은 OCR 모델을 불러와 더 걸려요)',
                            style: TextStyle(fontSize: 13.5, color: c.text),
                          ),
                        ),
                      ],
                    ),
                  if (preview != null && !working) ...[
                    Text(
                      preview!['summary'] as String,
                      style: TextStyle(fontSize: 13.5, color: c.text),
                    ),
                    if (TableData.fromJson(preview!['table'])
                        case final t?) ...[
                      const SizedBox(height: 8),
                      ResultTable(t),
                    ],
                    const SizedBox(height: 10),
                    Row(
                      children: [
                        FilledButton(
                          onPressed: _index,
                          child: const Text('색인 시작'),
                        ),
                        const SizedBox(width: 8),
                        TextButton(
                          onPressed: () => setState(() => preview = null),
                          child: const Text('취소'),
                        ),
                      ],
                    ),
                  ],
                  if (report != null) ...[
                    Text(
                      report!['summary'] as String,
                      style: TextStyle(fontSize: 13.5, color: c.text),
                    ),
                    if (TableData.fromJson(report!['table']) case final t?) ...[
                      const SizedBox(height: 8),
                      ResultTable(t),
                    ],
                  ],
                ],
              ),
            ),
            const SizedBox(height: 16),
            _Card(
              title: '내용으로 찾기',
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    children: [
                      Expanded(
                        child: TextField(
                          controller: query,
                          decoration: const InputDecoration(
                            hintText: '예: 계약 기간 · 로그인 버튼 · 견적',
                            border: OutlineInputBorder(),
                            isDense: true,
                          ),
                          onSubmitted: (_) => _search(),
                        ),
                      ),
                      const SizedBox(width: 8),
                      FilledButton.icon(
                        onPressed: working ? null : _search,
                        icon: const Icon(Icons.search, size: 18),
                        label: const Text('찾기'),
                      ),
                    ],
                  ),
                  if (found != null) ...[
                    const SizedBox(height: 10),
                    Text(
                      found!['summary'] as String,
                      style: TextStyle(fontSize: 13.5, color: c.text),
                    ),
                    if (TableData.fromJson(found!['table']) case final t?) ...[
                      const SizedBox(height: 8),
                      ResultTable(t),
                    ],
                  ],
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _Card extends StatelessWidget {
  const _Card({required this.title, required this.child, this.trailing});

  final String title;
  final Widget child;
  final Widget? trailing;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    return Container(
      padding: const EdgeInsets.all(18),
      decoration: BoxDecoration(
        color: c.card,
        border: Border.all(color: c.border),
        borderRadius: BorderRadius.circular(16),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Expanded(
                child: Text(
                  title,
                  style: TextStyle(
                    fontSize: 15,
                    fontWeight: FontWeight.w800,
                    color: c.text,
                  ),
                ),
              ),
              ?trailing,
            ],
          ),
          const SizedBox(height: 10),
          child,
        ],
      ),
    );
  }
}
