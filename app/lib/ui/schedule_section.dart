import 'dart:async';
import 'dart:io';

import 'package:flutter/material.dart';

import '../api/host_client.dart';
import '../state/chat_controller.dart';
import 'theme.dart';

/// 홈의 "프로젝트 일정" 칸. 원본은 GitHub 마일스톤 하나이고, 글(이름 · 마감 · 배지 · 상태)은 호스트가
/// 내 역할 말투로 만들어 준다. 여기서는 그대로 그리기만 한다. 개발자와 비개발자는 같은 숫자를 다르게 본다.
class ScheduleSection extends StatefulWidget {
  const ScheduleSection({super.key, required this.ctrl, this.onSettings});

  final ChatController ctrl;

  /// 토큰 · 권한 오류일 때 "설정 열기"
  final VoidCallback? onSettings;

  @override
  State<ScheduleSection> createState() => _ScheduleSectionState();
}

class _ScheduleSectionState extends State<ScheduleSection> {
  /// 지금 보이는 일정이 누구의 어느 프로젝트 것인지(계정이나 프로젝트가 바뀌면 다시 읽는다)
  String? _key;
  Map<String, dynamic>? _data;
  String? _failure;
  bool _retried = false;
  Timer? _retry;

  ChatController get ctrl => widget.ctrl;

  @override
  void dispose() {
    _retry?.cancel();
    super.dispose();
  }

  Future<void> _load(String key, String projectId) async {
    try {
      final data = await ctrl.client.schedule(projectId);
      if (!mounted || key != _key) return;
      setState(() {
        _data = data;
        _failure = null;
      });
      // 쉬운 제목을 호스트가 만드는 중이면 5초 뒤 한 번만 다시 읽는다. 그때도 덜 됐으면 다음에 홈에 올 때 보인다
      if (data['plain_pending'] == true && !_retried) {
        _retried = true;
        _retry = Timer(const Duration(seconds: 5), () => _load(key, projectId));
      }
    } on Object catch (e) {
      // 일정 칸은 홈의 일부다. 못 읽어도 홈은 그대로 두고 이유만 보인다
      if (!mounted || key != _key) return;
      setState(() => _failure = e is HostException ? e.message : '일정을 읽지 못했어요. 호스트 연결을 확인해 주세요');
    }
  }

  @override
  Widget build(BuildContext context) {
    final projectId = ctrl.project?['id'] as String?;
    if (projectId == null) return const SizedBox.shrink();
    final key = '${ctrl.meId}|$projectId';
    if (key != _key) {
      _key = key;
      _data = null;
      _failure = null;
      _retried = false;
      _retry?.cancel();
      _load(key, projectId);
    }
    final c = context.colors;
    final dev = ctrl.me?['role'] == 'dev';
    final data = _data;
    final milestones = ((data?['milestones'] as List?) ?? const []).cast<Map<String, dynamic>>();
    final message = data?['message'] as String?;
    return Padding(
      padding: const EdgeInsets.only(top: 32),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          // 제목 줄. 오른쪽(Spacer 뒤)에 "새 일정" 버튼이 붙을 자리
          Row(
            crossAxisAlignment: CrossAxisAlignment.end,
            children: [
              Text('프로젝트 일정', style: TextStyle(fontSize: 17, fontWeight: FontWeight.w800, color: c.text)),
              if (dev && milestones.isNotEmpty) ...[
                const SizedBox(width: 10),
                Text('GitHub 마일스톤 · 열린 것 ${milestones.length}개', style: TextStyle(fontSize: 13, color: c.muted)),
              ],
              const Spacer(),
            ],
          ),
          const SizedBox(height: 10),
          if (_failure != null)
            _note(c, _failure!)
          else if (data == null)
            _note(c, '일정을 불러오는 중…')
          else if (message != null) ...[
            _note(c, message),
            if (data['error'] == true && widget.onSettings != null) ...[
              const SizedBox(height: 8),
              OutlinedButton.icon(
                onPressed: widget.onSettings,
                icon: const Icon(Icons.settings_outlined, size: 16),
                label: const Text('설정 열기'),
              ),
            ],
          ] else if (milestones.isEmpty)
            _note(c, '아직 일정이 없어요')
          else
            for (final m in milestones)
              Padding(
                padding: const EdgeInsets.only(bottom: 12),
                child: _MilestoneCard(key: ValueKey('$key|${m['number']}'), milestone: m, dev: dev, nameOf: ctrl.accountName),
              ),
        ],
      ),
    );
  }

  Widget _note(AppColors c, String text) => Text(text, style: TextStyle(fontSize: 14, color: c.muted));
}

/// 일정 하나. 남은 할 일은 3개까지 보이고, 넘으면 "N개 더 보기"로 펼친다
class _MilestoneCard extends StatefulWidget {
  const _MilestoneCard({super.key, required this.milestone, required this.dev, required this.nameOf});

  final Map<String, dynamic> milestone;
  final bool dev;

  /// GitHub 로그인 → 앱 계정 이름(못 바꾸면 로그인 그대로)
  final String Function(String login) nameOf;

  @override
  State<_MilestoneCard> createState() => _MilestoneCardState();
}

class _MilestoneCardState extends State<_MilestoneCard> {
  static const shown = 3;
  bool _expanded = false;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final m = widget.milestone;
    final dev = widget.dev;
    final closed = m['closed'] as int;
    final total = m['total'] as int;
    final left = total - closed;
    // 마감이 가깝거나 지났다(호스트가 "진행 중"이 아닌 배지를 붙였다)
    final urgent = m['badge'] != '진행 중';
    final items = ((m['items'] as List?) ?? const []).cast<Map<String, dynamic>>();
    final visible = _expanded ? items : items.take(shown).toList();
    final more = items.length - visible.length;
    return Container(
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: c.card,
        border: Border.all(color: c.border),
        borderRadius: BorderRadius.circular(16),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          // 이름 줄. 오른쪽에 "고치기" · "할 일 넣기" · "순서 정하기"가 붙을 자리
          Row(
            children: [
              Expanded(
                child: Text(
                  m['title'] as String,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(fontSize: 15, fontWeight: FontWeight.w800, color: c.text),
                ),
              ),
              const SizedBox(width: 8),
              if (dev)
                Text(
                  m['due_text'] as String,
                  style: TextStyle(
                    fontSize: 13,
                    fontWeight: FontWeight.w700,
                    color: urgent ? c.danger : c.muted,
                  ),
                )
              else
                _Badge(text: m['badge'] as String, urgent: urgent),
            ],
          ),
          if (!dev) ...[
            const SizedBox(height: 4),
            Wrap(
              children: [
                Text(m['due_text'] as String, style: TextStyle(fontSize: 13, color: c.muted)),
                Text(' · ', style: TextStyle(fontSize: 13, color: c.muted)),
                Text(m['status'] as String? ?? '', style: TextStyle(fontSize: 13, color: c.text)),
              ],
            ),
          ],
          const SizedBox(height: 10),
          ClipRRect(
            borderRadius: BorderRadius.circular(4),
            child: LinearProgressIndicator(
              value: total == 0 ? 0 : closed / total,
              minHeight: 6,
              color: c.accent,
              backgroundColor: c.border,
            ),
          ),
          const SizedBox(height: 6),
          Text(
            dev ? '닫힘 $closed · 열림 $left (${m['percent']}%)' : '할 일 $total개 중 $closed개 끝남 · $left개 남음',
            style: TextStyle(fontSize: 12.5, color: c.muted),
          ),
          if (items.isNotEmpty) ...[
            const SizedBox(height: 10),
            if (!dev)
              Padding(
                padding: const EdgeInsets.only(bottom: 4),
                child: Text('먼저 할 일', style: TextStyle(fontSize: 13, fontWeight: FontWeight.w700, color: c.text)),
              ),
            for (final i in visible) dev ? _devItem(c, i) : _plainItem(c, i),
            if (more > 0)
              TextButton(
                onPressed: () => setState(() => _expanded = true),
                style: TextButton.styleFrom(padding: EdgeInsets.zero, visualDensity: VisualDensity.compact),
                child: Text('$more개 더 보기'),
              ),
          ],
          if (dev && m['url'] is String) ...[
            const SizedBox(height: 6),
            TextButton.icon(
              onPressed: () => _openInBrowser(m['url'] as String),
              style: TextButton.styleFrom(padding: EdgeInsets.zero, visualDensity: VisualDensity.compact),
              icon: const Icon(Icons.open_in_new, size: 15),
              label: const Text('GitHub에서 열기'),
            ),
          ],
        ],
      ),
    );
  }

  /// 개발자: 앞에 우선순위 숫자, `#14 제목 · 담당`
  Widget _devItem(AppColors c, Map<String, dynamic> i) {
    final login = i['assignee'] as String?;
    final who = login == null ? '담당 없음' : widget.nameOf(login);
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 3),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          SizedBox(
            width: 20,
            child: Text(
              i['priority'] == null ? '' : '${i['priority']}',
              style: TextStyle(fontSize: 13, fontWeight: FontWeight.w800, color: c.accent),
            ),
          ),
          Expanded(
            child: Text('#${i['number']} ${i['title']} · $who', style: TextStyle(fontSize: 13.5, color: c.text)),
          ),
        ],
      ),
    );
  }

  /// 비개발자: 쉬운 말 제목 + 맡은 사람. 번호는 보이지 않는다
  Widget _plainItem(AppColors c, Map<String, dynamic> i) {
    final login = i['assignee'] as String?;
    final who = login == null ? '(아직 맡은 사람 없음)' : '(${widget.nameOf(login)}님이 맡음)';
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 3),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          SizedBox(width: 14, child: Text('·', style: TextStyle(fontSize: 13.5, color: c.muted))),
          Expanded(child: Text('${i['title']} $who', style: TextStyle(fontSize: 13.5, color: c.text))),
        ],
      ),
    );
  }
}

/// 비개발자 마감 배지. 마감이 가깝거나 지났으면 붉게
class _Badge extends StatelessWidget {
  const _Badge({required this.text, required this.urgent});

  final String text;
  final bool urgent;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final tone = urgent ? c.danger : c.muted;
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
      decoration: BoxDecoration(
        color: tone.withValues(alpha: 0.12),
        borderRadius: BorderRadius.circular(8),
      ),
      child: Text(text, style: TextStyle(fontSize: 12, fontWeight: FontWeight.w700, color: tone)),
    );
  }
}

/// 마일스톤 페이지를 기본 브라우저로 연다(데스크톱 앱이라 Windows 기본 처리기에 맡긴다)
void _openInBrowser(String url) {
  if (!url.startsWith('https://')) return;
  if (Platform.isWindows) {
    Process.start('rundll32', ['url.dll,FileProtocolHandler', url]);
  } else if (Platform.isMacOS) {
    Process.start('open', [url]);
  } else {
    Process.start('xdg-open', [url]);
  }
}
