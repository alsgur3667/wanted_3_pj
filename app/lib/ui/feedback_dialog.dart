import 'dart:async';

import 'package:flutter/material.dart';

import '../api/host_client.dart';
import '../platform/app_version.dart';
import '../platform/folder_opener.dart';
import '../platform/path_picker.dart';
import 'glass.dart';
import 'theme.dart';

/// 앱 «의견 보내기»(11/16 공유용 배포본). 쓴 글 · 진단 정보 · 호스트 기록 끝부분을 zip 하나로 저장한다.
/// 저장 위치는 사용자가 고른다. 저장 전에 «담길 내용 보기» 로 zip 에 들어갈 글을 그대로 본다.
Future<void> showFeedbackDialog(BuildContext context, HostClient client) =>
    showDialog<void>(context: context, builder: (_) => FeedbackDialog(client: client));

class FeedbackDialog extends StatefulWidget {
  const FeedbackDialog({super.key, required this.client});

  final HostClient client;

  @override
  State<FeedbackDialog> createState() => _FeedbackDialogState();
}

class _FeedbackDialogState extends State<FeedbackDialog> {
  final _text = TextEditingController();
  bool _includeLog = true, _busy = false;
  String? _folder, _saved, _error;
  Map<String, dynamic>? _preview;

  @override
  void dispose() {
    _text.dispose();
    super.dispose();
  }

  Future<void> _run(Future<void> Function() act) async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await act();
    } on HostException catch (e) {
      if (mounted) setState(() => _error = e.message);
    } on Object catch (e) {
      if (mounted) setState(() => _error = '하지 못했어요: $e');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _showPreview() => _run(() async {
        final files = await widget.client.feedbackPreview(_text.text, appVersion, includeLog: _includeLog);
        if (mounted) setState(() => _preview = files);
      });

  Future<void> _pick() async {
    final folder = await pathPicker.folder(title: '의견 파일을 저장할 폴더 고르기');
    if (folder != null && mounted) setState(() => _folder = folder);
  }

  Future<void> _save() => _run(() async {
        setState(() => _saved = null);
        final path = await widget.client.feedbackBundle(_text.text, appVersion, includeLog: _includeLog, dest: _folder!);
        if (mounted) setState(() => _saved = path);
      });

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final small = TextStyle(fontSize: 12.5, color: c.muted, height: 1.45);
    final canSave = !_busy && _text.text.trim().isNotEmpty && _folder != null;
    return AlertDialog(
      title: const Text('의견 보내기'),
      content: SizedBox(
        width: 620,
        child: SingleChildScrollView(
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, mainAxisSize: MainAxisSize.min, children: [
            Text('불편한 점 · 오류 · 바라는 점을 적어 주세요. 진단 정보와 함께 파일 하나로 저장되고, 그 파일을 보내 주시면 됩니다.', style: small),
            const SizedBox(height: 10),
            TextField(
              key: const Key('fb-text'),
              controller: _text,
              minLines: 4,
              maxLines: 10,
              onChanged: (_) => setState(() => _preview = null), // 글을 고치면 예전 미리 보기를 지운다
              decoration: const InputDecoration(hintText: '예: 파일 정리에서 «옮기기» 를 눌렀는데 아무 일도 없었어요', border: OutlineInputBorder()),
            ),
            const SizedBox(height: 8),
            CheckboxListTile(
              key: const Key('fb-include-log'),
              contentPadding: EdgeInsets.zero,
              controlAffinity: ListTileControlAffinity.leading,
              value: _includeLog,
              onChanged: (v) => setState(() {
                _includeLog = v ?? true;
                _preview = null;
              }),
              title: const Text('호스트 기록 함께 담기'),
              subtitle: Text('오류를 찾는 데 씁니다. 사용자 폴더 경로 · 토큰처럼 보이는 값은 가리지만, 저장 전에 «담길 내용 보기» 로 확인해 주세요', style: small),
            ),
            Text('함께 담기는 것: 앱 · Windows · Python 버전, Claude CLI 상태, git · gh 로그인 여부. 대화 내용은 담지 않습니다.', style: small),
            Align(
              alignment: Alignment.centerLeft,
              child: TextButton(key: const Key('fb-preview'), onPressed: _busy ? null : () => unawaited(_showPreview()), child: const Text('담길 내용 보기')),
            ),
            if (_preview != null)
              Container(
                constraints: const BoxConstraints(maxHeight: 260),
                padding: const EdgeInsets.all(10),
                decoration: glass(context, radius: 8, shadow: false),
                child: SingleChildScrollView(
                  child: SelectableText(
                    [for (final e in _preview!.entries) '── ${e.key} ──\n${e.value}'].join('\n\n'),
                    style: TextStyle(fontSize: 12, color: c.text, fontFamily: 'Consolas', fontFamilyFallback: const ['Malgun Gothic'], height: 1.4),
                  ),
                ),
              ),
            const SizedBox(height: 10),
            Row(children: [
              OutlinedButton.icon(
                key: const Key('fb-pick'),
                onPressed: _busy ? null : () => unawaited(_pick()),
                icon: const Icon(Icons.folder_open, size: 18),
                label: const Text('저장할 폴더 고르기'),
              ),
              const SizedBox(width: 10),
              Expanded(child: Text(_folder ?? '아직 고르지 않았어요', style: small, overflow: TextOverflow.ellipsis)),
            ]),
            if (_error != null) Padding(padding: const EdgeInsets.only(top: 8), child: Text(_error!, style: small.copyWith(color: c.danger))),
            if (_saved != null)
              Padding(
                padding: const EdgeInsets.only(top: 10),
                child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  SelectableText('저장했어요: $_saved', style: TextStyle(fontSize: 13, color: c.text)),
                  Text('이 파일을 카톡 · 메일로 보내 주세요.', style: small),
                  TextButton(key: const Key('fb-open'), onPressed: () => unawaited(openFolder(_folder!)), child: const Text('폴더 열기')),
                ]),
              ),
          ]),
        ),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.of(context).pop(), child: const Text('닫기')),
        FilledButton(key: const Key('fb-save'), onPressed: canSave ? () => unawaited(_save()) : null, child: const Text('저장')),
      ],
    );
  }
}
