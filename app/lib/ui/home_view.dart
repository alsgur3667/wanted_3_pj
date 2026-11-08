import 'package:flutter/material.dart';

import '../state/chat_controller.dart';
import 'schedule_section.dart';
import 'theme.dart';

const fileHint = '예: 다운로드 폴더를 종류별로 정리해 줘 · «계약 기간» 들어간 파일 찾아 줘';

/// 홈: 인사, 바로 시작 카드, 프로젝트 일정, 최근 대화, 오른쪽에 모델 상태 · 에이전트.
class HomeView extends StatelessWidget {
  const HomeView({super.key, required this.ctrl, this.onSettings});

  final ChatController ctrl;

  /// 설정 화면 열기(일정을 못 읽었을 때 토큰을 고치러 간다)
  final VoidCallback? onSettings;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final hasProject = ctrl.projects.isNotEmpty;
    return LayoutBuilder(
      builder: (context, size) {
        // 넓으면 오른쪽 패널, 좁으면(화면 배율이 큰 노트북 등) 같은 카드를 아래에 붙인다. 숨기지 않는다
        final wide = size.maxWidth >= 900;
        final sideCards = <Widget>[
          ModelStatusCard(ctrl: ctrl),
          const SizedBox(height: 16),
          AgentListCard(ctrl: ctrl, compact: true),
        ];
        final main = ListView(
          padding: const EdgeInsets.fromLTRB(32, 40, 32, 32),
          children: [
            Center(child: Image.asset('assets/logo.png', width: 72, height: 72)),
            const SizedBox(height: 14),
            Center(
              child: Text.rich(
                TextSpan(
                  children: [
                    const TextSpan(text: '안녕하세요, '),
                    TextSpan(
                      text: '${ctrl.me?['name'] ?? ''}님',
                      style: TextStyle(color: c.accent),
                    ),
                  ],
                ),
                style: TextStyle(
                  fontSize: 32,
                  fontWeight: FontWeight.w800,
                  color: c.text,
                  letterSpacing: -0.5,
                ),
              ),
            ),
            const SizedBox(height: 8),
            Center(
              child: Text(
                '팀 전담 매니저와 직원들이 일을 정리하고 전해요',
                style: TextStyle(fontSize: 16, color: c.muted),
              ),
            ),
            const SizedBox(height: 28),
            ListenableBuilder(
              listenable: ctrl.automation,
              builder: (context, _) => _AutomationCard(ctrl: ctrl),
            ),
            Wrap(
              spacing: 14,
              runSpacing: 14,
              alignment: WrapAlignment.center,
              children: [
                _StartCard(
                  icon: Icons.chat_bubble_outline,
                  tone: const Color(0xFF5B8FD6),
                  title: '일반 대화',
                  body: '프로젝트와 상관없이 매니저에게',
                  onTap: () => ctrl.newPersonal(),
                ),
                _StartCard(
                  icon: Icons.folder_open_outlined,
                  tone: const Color(0xFF1E9C8D),
                  title: '파일 정리 · 검색',
                  body: '내 PC 폴더 정리, 문서 · 캡처 속 글자 찾기',
                  onTap: () => ctrl.show(Screen.files),
                ),
                _StartCard(
                  icon: Icons.campaign_outlined,
                  tone: const Color(0xFF8A6BD6),
                  title: '진행 보고',
                  body: hasProject ? '#개발에서 «진행 보고 보내 줘»' : '프로젝트가 있어야 해요',
                  onTap: hasProject ? () => ctrl.openChannelNamed('개발') : null,
                ),
                _StartCard(
                  icon: Icons.playlist_add_check,
                  tone: const Color(0xFFD68A3A),
                  title: '할 일 만들기',
                  body: hasProject ? '#요청에서 요청을 할 일로' : '프로젝트가 있어야 해요',
                  onTap: hasProject ? () => ctrl.openChannelNamed('요청') : null,
                ),
              ],
            ),
            ScheduleSection(ctrl: ctrl, onSettings: onSettings),
            const SizedBox(height: 32),
            Text(
              '최근 대화',
              style: TextStyle(
                fontSize: 17,
                fontWeight: FontWeight.w800,
                color: c.text,
              ),
            ),
            const SizedBox(height: 10),
            if (ctrl.recent.isEmpty)
              Text(
                '아직 대화가 없어요. 위의 카드로 시작해 보세요',
                style: TextStyle(fontSize: 14, color: c.muted),
              )
            else
              Material(
                color: c.card,
                clipBehavior: Clip.antiAlias,
                shape: RoundedRectangleBorder(
                  borderRadius: BorderRadius.circular(16),
                  side: BorderSide(color: c.border),
                ),
                child: Column(
                  children: [
                    for (final r in ctrl.recent)
                      ListTile(
                        leading: Icon(
                          r['project_id'] == null
                              ? Icons.person_outline
                              : Icons.tag,
                          color: c.muted,
                        ),
                        title: Text(
                          r['title'] as String,
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(
                            fontSize: 14.5,
                            fontWeight: FontWeight.w700,
                            color: c.text,
                          ),
                        ),
                        subtitle: Text(
                          '${r['place']} · ${r['last']}',
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(fontSize: 13, color: c.muted),
                        ),
                        trailing: Text(
                          ago(r['at'] as String),
                          style: TextStyle(fontSize: 12.5, color: c.muted),
                        ),
                        onTap: () => ctrl.open(
                          r['id'] as String,
                          inProject: r['project_id'] as String?,
                        ),
                      ),
                  ],
                ),
              ),
            if (!wide) ...[const SizedBox(height: 28), ...sideCards],
          ],
        );
        if (!wide) return main;
        final side = ListView(
          padding: const EdgeInsets.fromLTRB(0, 24, 24, 24),
          children: sideCards,
        );
        return Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Expanded(child: main),
            SizedBox(width: 320, child: side),
          ],
        );
      },
    );
  }
}

/// «2분 전», «3시간 전», «10/22»
String ago(String iso) {
  final at = DateTime.tryParse(iso)?.toLocal();
  if (at == null) return '';
  final d = DateTime.now().difference(at);
  if (d.inMinutes < 1) return '방금';
  if (d.inHours < 1) return '${d.inMinutes}분 전';
  if (d.inDays < 1) return '${d.inHours}시간 전';
  return '${at.month}/${at.day}';
}

class _StartCard extends StatelessWidget {
  const _StartCard({
    required this.icon,
    required this.tone,
    required this.title,
    required this.body,
    this.onTap,
  });

  final IconData icon;
  final Color tone;
  final String title;
  final String body;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    return Opacity(
      opacity: onTap == null ? 0.5 : 1,
      child: Material(
        color: c.card,
        borderRadius: BorderRadius.circular(16),
        child: InkWell(
          borderRadius: BorderRadius.circular(16),
          onTap: onTap,
          child: Container(
            width: 200,
            height: 128,
            padding: const EdgeInsets.all(16),
            decoration: BoxDecoration(
              border: Border.all(color: c.border),
              borderRadius: BorderRadius.circular(16),
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    Container(
                      padding: const EdgeInsets.all(7),
                      decoration: BoxDecoration(
                        color: tone.withValues(alpha: 0.15),
                        borderRadius: BorderRadius.circular(10),
                      ),
                      child: Icon(icon, size: 20, color: tone),
                    ),
                    const Spacer(),
                    Icon(Icons.chevron_right, size: 18, color: c.muted),
                  ],
                ),
                const Spacer(),
                Text(
                  title,
                  style: TextStyle(
                    fontSize: 15,
                    fontWeight: FontWeight.w800,
                    color: c.text,
                  ),
                ),
                const SizedBox(height: 3),
                Text(
                  body,
                  maxLines: 2,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(fontSize: 12.5, color: c.muted),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

class _Box extends StatelessWidget {
  const _Box({required this.child});

  final Widget child;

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
      child: child,
    );
  }
}

Widget _dot(Color color) => Container(
  width: 8,
  height: 8,
  decoration: BoxDecoration(color: color, shape: BoxShape.circle),
);

const _ok = Color(0xFF2BB673);

/// 모델 상태: 이름 · 어디 · 응답 여부, 서버 GPU(연결 전이면 이유)
/// 쓸 모델 고르기. 호스트를 다시 켜면 host/.env 의 LLM_DEFAULT 로 돌아간다
class _ModelPicker extends StatelessWidget {
  const _ModelPicker({required this.ctrl});

  final ChatController ctrl;

  static const _names = {'cli': 'CLI', 'server': '서버', 'gpt': 'GPT'};

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final options = ((ctrl.modelChoice?['options'] as List?) ?? const []).cast<Map>();
    final value = ctrl.modelChoice?['choice'] as String?;
    final used = ctrl.modelChoice?['used'] as String?;
    return Row(
      children: [
        Text('쓸 모델', style: TextStyle(fontSize: 12.5, color: c.muted)),
        const SizedBox(width: 10),
        Expanded(
          child: DropdownButtonHideUnderline(
            child: DropdownButton<String>(
              isExpanded: true,
              value: options.any((o) => o['id'] == value) ? value : null,
              borderRadius: BorderRadius.circular(10),
              style: TextStyle(fontSize: 13.5, color: c.text, fontWeight: FontWeight.w600),
              dropdownColor: c.card,
              icon: Icon(Icons.expand_more, color: c.muted),
              items: [
                for (final o in options)
                  DropdownMenuItem(value: o['id'] as String, child: Text(o['label'] as String)),
              ],
              onChanged: ctrl.switchingModel
                  ? null
                  : (id) => id == null || id == value ? null : ctrl.setModelChoice(id),
            ),
          ),
        ),
        // 자동이면 마지막으로 누가 답했는지(서버가 안 돼 GPT 로 넘어갔는지) 보인다
        if (value == 'auto' && used != null)
          Text('마지막 답: ${_names[used] ?? used}', style: TextStyle(fontSize: 12, color: c.muted)),
      ],
    );
  }
}

/// CLI 모델 고르기. CLI 가 있는 호스트에서만 보인다
class _CliModelPicker extends StatelessWidget {
  const _CliModelPicker({required this.ctrl});

  final ChatController ctrl;

  static const _labels = {'haiku': '빠르고 작음 (haiku)', 'sonnet': '기본 (sonnet)', 'opus': '가장 큼 (opus)'};

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final options = ((ctrl.cliModel?['options'] as List?) ?? const []).cast<String>();
    final value = ctrl.cliModel?['alias'] as String?;
    return Row(
      children: [
        Text('CLI 모델', style: TextStyle(fontSize: 12.5, color: c.muted)),
        const SizedBox(width: 10),
        Expanded(
          child: DropdownButtonHideUnderline(
            child: DropdownButton<String>(
              isExpanded: true,
              value: options.contains(value) ? value : null,
              borderRadius: BorderRadius.circular(10),
              style: TextStyle(fontSize: 13.5, color: c.text, fontWeight: FontWeight.w600),
              dropdownColor: c.card,
              icon: Icon(Icons.expand_more, color: c.muted),
              items: [
                for (final o in options) DropdownMenuItem(value: o, child: Text(_labels[o] ?? o)),
              ],
              onChanged: ctrl.switchingModel
                  ? null
                  : (id) => id == null || id == value ? null : ctrl.setCliModel(id),
            ),
          ),
        ),
      ],
    );
  }
}

class ModelStatusCard extends StatelessWidget {
  const ModelStatusCard({super.key, required this.ctrl, this.detailed = false});

  final ChatController ctrl;
  final bool detailed;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final model = (ctrl.status?['model'] as Map?)?.cast<String, dynamic>();
    final gpu = (ctrl.status?['gpu'] as Map?)?.cast<String, dynamic>();
    final ok = model?['ok'] == true;
    return _Box(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Text(
                '모델 상태',
                style: TextStyle(
                  fontSize: 15,
                  fontWeight: FontWeight.w800,
                  color: c.text,
                ),
              ),
              const Spacer(),
              IconButton(
                tooltip: '다시 확인',
                visualDensity: VisualDensity.compact,
                iconSize: 18,
                onPressed: ctrl.checkingStatus ? null : ctrl.refreshStatus,
                icon: Icon(Icons.refresh, color: c.muted),
              ),
            ],
          ),
          // 모델 전환(서버 · GPT · 자동). 바꿀 수 없는 호스트(host/.env 에 LLM_SERVER_* · LLM_GPT_* 없음)면 숨긴다
          if (ctrl.canSwitchModel) _ModelPicker(ctrl: ctrl),
          if (ctrl.canPickCliModel) _CliModelPicker(ctrl: ctrl),
          const SizedBox(height: 8),
          Container(
            padding: const EdgeInsets.all(12),
            decoration: BoxDecoration(
              border: Border.all(color: c.border),
              borderRadius: BorderRadius.circular(12),
            ),
            child: Row(
              children: [
                Icon(Icons.memory, color: c.accent),
                const SizedBox(width: 10),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        model?['name'] as String? ??
                            (ctrl.checkingStatus ? '확인 중…' : '모델 없음'),
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: TextStyle(
                          fontSize: 13.5,
                          fontWeight: FontWeight.w700,
                          color: c.text,
                        ),
                      ),
                      if (model?['where'] != null)
                        Text(
                          model!['where'] as String,
                          style: TextStyle(fontSize: 12, color: c.muted),
                        ),
                    ],
                  ),
                ),
                if (model != null) ...[
                  _dot(ok ? _ok : c.danger),
                  const SizedBox(width: 6),
                  Text(
                    ok ? '응답함' : '꺼짐',
                    style: TextStyle(
                      fontSize: 12.5,
                      color: ok ? _ok : c.danger,
                    ),
                  ),
                ],
              ],
            ),
          ),
          if (model != null && !ok)
            Padding(
              padding: const EdgeInsets.only(top: 8),
              child: Text(
                model['message'] as String? ?? '',
                style: TextStyle(fontSize: 12.5, color: c.muted),
              ),
            ),
          const SizedBox(height: 14),
          Row(
            children: [
              Text(
                '서버 GPU',
                style: TextStyle(
                  fontSize: 13,
                  fontWeight: FontWeight.w700,
                  color: c.text,
                ),
              ),
              const SizedBox(width: 8),
              if (gpu?['available'] != true) _Tag(text: '연결 전'),
              // 연결되면 «RTX 4090 · GPU 1»처럼 어느 카드인지 보인다
              if (gpu?['available'] == true && gpu!['name'] != null)
                Flexible(
                  child: Text(
                    '${gpu['name']}${gpu['index'] != null ? ' · GPU ${gpu['index']}' : ''}',
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(fontSize: 12, color: c.muted),
                  ),
                ),
            ],
          ),
          const SizedBox(height: 6),
          // 연결 전에도 막대 자리는 보인다(비어 있고 «—»). 감시 도구가 붙으면 숫자가 채워진다
          ..._gpuBars(gpu?['available'] == true ? gpu! : const {}),
          if (gpu?['available'] != true)
            Padding(
              padding: const EdgeInsets.only(top: 6),
              child: Text(
                gpu?['message'] as String? ?? '확인 중…',
                style: TextStyle(fontSize: 12, color: c.muted),
              ),
            ),
          if (detailed) ...[
            const SizedBox(height: 14),
            Text(
              '음성 인식(STT)',
              style: TextStyle(
                fontSize: 13,
                fontWeight: FontWeight.w700,
                color: c.text,
              ),
            ),
            const SizedBox(height: 6),
            Text(
              'Whisper 연결 전 — 회의 서기 직원이 붙으면 여기와 입력칸의 마이크가 켜져요',
              style: TextStyle(fontSize: 12.5, color: c.muted),
            ),
          ],
        ],
      ),
    );
  }
}

List<Widget> _gpuBars(Map gpu) {
  num? pct(Object? v) => v is num ? v / 100 : null;
  final used = gpu['vram_used'], total = gpu['vram_total'];
  return [
    _Bar(
      label: 'GPU',
      value: pct(gpu['gpu']),
      text: gpu['gpu'] is num ? '${gpu['gpu']}%' : '—',
    ),
    _Bar(
      label: 'VRAM',
      value: used is num && total is num && total > 0 ? used / total : null,
      text: used is num && total is num ? '$used / $total GB' : '—',
    ),
    _Bar(
      label: 'CPU',
      value: pct(gpu['cpu']),
      text: gpu['cpu'] is num ? '${gpu['cpu']}%' : '—',
    ),
    _Bar(
      label: 'RAM',
      value: pct(gpu['ram']),
      text: gpu['ram'] is num ? '${gpu['ram']}%' : '—',
    ),
  ];
}

/// «연결 전» 같은 작은 회색 표시
class _Tag extends StatelessWidget {
  const _Tag({required this.text});

  final String text;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 1),
      decoration: BoxDecoration(
        border: Border.all(color: c.border),
        borderRadius: BorderRadius.circular(6),
      ),
      child: Text(
        text,
        style: TextStyle(
          fontSize: 10.5,
          fontWeight: FontWeight.w700,
          color: c.muted,
        ),
      ),
    );
  }
}

class _Bar extends StatelessWidget {
  const _Bar({required this.label, required this.value, required this.text});

  final String label;

  /// 0~1. null이면 연결 전이라 빈 막대
  final num? value;
  final String text;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 4),
      child: Row(
        children: [
          SizedBox(
            width: 44,
            child: Text(
              label,
              style: TextStyle(fontSize: 12.5, color: c.muted),
            ),
          ),
          Expanded(
            child: ClipRRect(
              borderRadius: BorderRadius.circular(4),
              child: LinearProgressIndicator(
                value: (value ?? 0).clamp(0, 1).toDouble(),
                minHeight: 6,
                color: c.accent,
                backgroundColor: c.border,
              ),
            ),
          ),
          const SizedBox(width: 8),
          SizedBox(
            width: 96,
            child: Text(
              text,
              textAlign: TextAlign.right,
              style: TextStyle(
                fontSize: 12,
                color: value == null ? c.muted : c.text,
              ),
            ),
          ),
        ],
      ),
    );
  }
}

/// 에이전트(직원) 목록. host/agents에 폴더를 넣으면 여기에 자동으로 붙는다.
class AgentListCard extends StatelessWidget {
  const AgentListCard({
    super.key,
    required this.ctrl,
    this.compact = false,
    this.onSettings,
  });

  final ChatController ctrl;
  final bool compact;
  final VoidCallback? onSettings;

  static const icons = {
    'fileflow': Icons.folder_outlined,
    'tracker': Icons.task_alt,
  };

  /// (id, 아이콘, 이름, 하는 일) — PRD의 전문 직원 중 아직 폴더가 없는 것
  static const planned = [
    ('scribe', Icons.mic_none, '회의 서기', '회의 녹음 → 결정 · 보류 · 할 일 정리'),
    ('reporter', Icons.insights_outlined, '보고 담당', '직군별 진행 요약과 근거 링크'),
  ];

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    return _Box(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Text(
                '에이전트',
                style: TextStyle(
                  fontSize: 15,
                  fontWeight: FontWeight.w800,
                  color: c.text,
                ),
              ),
              const Spacer(),
              if (compact)
                TextButton(
                  onPressed: () => ctrl.show(Screen.agents),
                  child: const Text('모두 보기 →'),
                ),
            ],
          ),
          const SizedBox(height: 6),
          _AgentRow(
            icon: Icons.support_agent,
            name: '팀 전담 매니저',
            body: '요청을 이해하고 알맞은 직원에게 맡겨요',
            ready: (ctrl.status?['model'] as Map?)?['ok'] == true,
            note: '모델이 응답해야 일해요',
          ),
          for (final a in ctrl.agents)
            _AgentRow(
              icon: icons[a['id']] ?? Icons.smart_toy_outlined,
              name: a['name'] as String,
              body: a['description'] as String,
              ready: (a['missing'] as List).isEmpty,
              note: '설정 필요',
              compact: compact,
            ),
          // 준비 중인 직원: 자리만 보인다(빈 점). 폴더를 넣으면 위 목록으로 옮겨 간다
          for (final p in planned)
            if (!ctrl.agents.any((a) => a['id'] == p.$1))
              _AgentRow(
                icon: p.$2,
                name: p.$3,
                body: p.$4,
                ready: false,
                note: '연결 전',
                compact: compact,
                planned: true,
              ),
          if (!compact) ...[
            const SizedBox(height: 10),
            Text(
              '새 직원은 host/agents/<이름>/agent.py로 넣으면 다시 켰을 때 여기에 붙어요 (예정: 회의 서기 · 통역)',
              style: TextStyle(fontSize: 12.5, color: c.muted),
            ),
            if (onSettings != null) ...[
              const SizedBox(height: 10),
              OutlinedButton.icon(
                onPressed: onSettings,
                icon: const Icon(Icons.settings_outlined, size: 16),
                label: const Text('직원 설정 열기'),
              ),
            ],
          ],
        ],
      ),
    );
  }
}

class _AgentRow extends StatelessWidget {
  const _AgentRow({
    required this.icon,
    required this.name,
    required this.body,
    required this.ready,
    required this.note,
    this.compact = false,
    this.planned = false,
  });

  final IconData icon;
  final String name;
  final String body;
  final bool ready;
  final String note;
  final bool compact;

  /// 아직 없는 직원(자리만): 흐리게, 빈 점
  final bool planned;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    return Opacity(
      opacity: planned ? 0.55 : 1,
      child: Padding(
        padding: const EdgeInsets.symmetric(vertical: 8),
        child: Row(
          children: [
            Container(
              padding: const EdgeInsets.all(8),
              decoration: BoxDecoration(
                color: c.accent.withValues(alpha: 0.12),
                borderRadius: BorderRadius.circular(10),
              ),
              child: Icon(icon, size: 20, color: c.accent),
            ),
            const SizedBox(width: 12),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    name,
                    style: TextStyle(
                      fontSize: 14,
                      fontWeight: FontWeight.w700,
                      color: c.text,
                    ),
                  ),
                  Text(
                    ready ? body : '$body · $note',
                    maxLines: compact ? 1 : 3,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(fontSize: 12.5, color: c.muted),
                  ),
                ],
              ),
            ),
            const SizedBox(width: 8),
            Tooltip(
              message: ready ? '일할 수 있음' : note,
              child: planned
                  ? Container(
                      width: 10,
                      height: 10,
                      decoration: BoxDecoration(
                        shape: BoxShape.circle,
                        border: Border.all(color: c.muted),
                      ),
                    )
                  : _dot(ready ? _ok : c.muted),
            ),
          ],
        ),
      ),
    );
  }
}

/// 에이전트 화면 · 모델 관리 화면: 가운데에 카드 하나를 크게
/// 자동화 작업 상태 카드. 도는 중과 끝남 중 하나만 보인다. 맡길 일이 없으면 보이지 않는다.
class _AutomationCard extends StatelessWidget {
  const _AutomationCard({required this.ctrl});

  final ChatController ctrl;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final auto = ctrl.automation;
    if (!auto.available || (auto.running == 0 && !auto.needsReview)) return const SizedBox.shrink();
    final running = auto.running > 0;
    // 시안 «홈 · 요약 카드»: 최근 실행의 합침 · 포기 · 건너뜀과, 사람이 할 일
    final n = auto.counts;
    final gaveUp = ((n['gave_up'] as num?) ?? 0) + ((n['blocked'] as num?) ?? 0);
    final parts = [
      if (((n['merged'] as num?) ?? 0) > 0) '합침 ${n['merged']}',
      if (gaveUp > 0) '포기 $gaveUp',
      if (((n['skipped'] as num?) ?? 0) > 0) '건너뜀 ${n['skipped']}',
    ];
    final ask = auto.summary?['review'] == true ? 'main 으로 보내기 전에 확인해 주세요' : '확인할 이슈 ${auto.waiting}개가 있어요';
    final line = n.isEmpty ? (auto.waiting > 0 ? '확인할 이슈 ${auto.waiting}개가 있어요' : '') : [...parts, ask].join(' · ');
    return Padding(
      key: const Key('automation-home-card'),
      padding: const EdgeInsets.only(bottom: 18),
      child: Material(
        color: c.card,
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12), side: BorderSide(color: c.accent.withValues(alpha: 0.5))),
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: Row(
            children: [
              Icon(running ? Icons.play_circle_outline : Icons.task_alt, color: c.accent),
              const SizedBox(width: 12),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      running ? '자동화 작업 ${auto.running}개 진행 중' : '자동화 작업이 끝났어요',
                      style: TextStyle(fontSize: 15.5, fontWeight: FontWeight.w800, color: c.text),
                    ),
                    if (!running && line.isNotEmpty) Text(line, style: TextStyle(fontSize: 13.5, color: c.muted)),
                  ],
                ),
              ),
              FilledButton(onPressed: () => ctrl.show(Screen.automation), child: Text(running ? '지켜보기' : '확인하러 가기')),
            ],
          ),
        ),
      ),
    );
  }
}

class PanelPage extends StatelessWidget {
  const PanelPage({super.key, required this.title, required this.child});

  final String title;
  final Widget child;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    return Center(
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 720),
        child: ListView(
          padding: const EdgeInsets.all(32),
          children: [
            Text(
              title,
              style: TextStyle(
                fontSize: 24,
                fontWeight: FontWeight.w800,
                color: c.text,
              ),
            ),
            const SizedBox(height: 16),
            child,
          ],
        ),
      ),
    );
  }
}
