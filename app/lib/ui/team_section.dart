import 'package:flutter/material.dart';

import '../api/host_client.dart';
import 'theme.dart';

/// 설정 화면 맨 위의 «팀» 칸. 팀 파일은 팀 저장소의 `.agency/team.yaml`이고,
/// 여기서는 그 저장소 이름과 «나는 누구»만 고른다. 토큰은 host/.env에만 둔다.
class TeamSection extends StatefulWidget {
  const TeamSection({super.key, required this.client});

  final HostClient client;

  @override
  State<TeamSection> createState() => _TeamSectionState();
}

class _TeamSectionState extends State<TeamSection> {
  final repo = TextEditingController();
  Map<String, dynamic>? status;
  String? me;
  bool saving = false;
  String? error;

  @override
  void initState() {
    super.initState();
    widget.client.team().then(_apply).catchError((Object e) {
      if (mounted) setState(() => error = '불러오지 못했다: $e');
    });
  }

  @override
  void dispose() {
    repo.dispose();
    super.dispose();
  }

  void _apply(Map<String, dynamic> s) {
    if (!mounted) return;
    setState(() {
      status = s;
      repo.text = (s['repo'] as String?) ?? repo.text;
      me = (s['me'] as Map?)?['id'] as String?;
      error = null;
    });
  }

  Future<void> _save({String? meId}) async {
    setState(() => saving = true);
    try {
      _apply(await widget.client.saveTeamConfig(repo: repo.text.trim(), me: meId ?? me ?? ''));
    } on HostException catch (e) {
      setState(() => error = e.message);
    } finally {
      if (mounted) setState(() => saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final ok = status?['ok'] == true;
    final members = ok ? ((status!['team'] as Map)['members'] as List).cast<Map<String, dynamic>>() : <Map<String, dynamic>>[];
    final message = error ?? (ok ? status!['warning'] as String? : status?['error'] as String?);
    return Container(
      margin: const EdgeInsets.only(bottom: 16),
      padding: const EdgeInsets.all(18),
      decoration: BoxDecoration(color: c.card, border: Border.all(color: c.border), borderRadius: BorderRadius.circular(14)),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Row(children: [
          const Text('팀', style: TextStyle(fontSize: 16, fontWeight: FontWeight.w700)),
          const SizedBox(width: 8),
          if (status != null)
            Text(ok ? '연결됨 · ${(status!['team'] as Map)['name']}' : '설정 필요',
                style: TextStyle(fontSize: 12.5, fontWeight: FontWeight.w600, color: ok ? c.accent : c.danger)),
        ]),
        const SizedBox(height: 4),
        Text('팀 저장소의 .agency/team.yaml에서 팀원 · 직군 · 팀 지침을 읽어요. GitHub 토큰은 host/.env의 GITHUB_TOKEN에 넣어요.',
            style: TextStyle(fontSize: 13, color: c.muted)),
        const SizedBox(height: 14),
        Row(children: [
          Expanded(
            child: TextField(
              controller: repo,
              decoration: const InputDecoration(
                  labelText: '팀 저장소 (owner/name)', hintText: '예: alsgur3667/wanted_3_pj', border: OutlineInputBorder(), isDense: true),
              onSubmitted: (_) => _save(),
            ),
          ),
          const SizedBox(width: 10),
          FilledButton(
            style: FilledButton.styleFrom(backgroundColor: c.text, foregroundColor: c.background),
            onPressed: saving ? null : _save,
            child: const Text('연결'),
          ),
        ]),
        if (members.isNotEmpty) ...[
          const SizedBox(height: 14),
          DropdownButtonFormField<String>(
            initialValue: members.any((m) => m['id'] == me) ? me : null,
            decoration: const InputDecoration(labelText: '나는 누구인가요', border: OutlineInputBorder(), isDense: true),
            items: [
              for (final m in members)
                DropdownMenuItem(value: m['id'] as String, child: Text('${m['name']} · ${m['role'] == 'dev' ? '개발자' : '비개발자'}')),
            ],
            onChanged: saving ? null : (id) => id == null ? null : _save(meId: id),
          ),
        ],
        if (message != null) ...[
          const SizedBox(height: 10),
          Text(message, style: TextStyle(fontSize: 13, color: ok && error == null ? c.muted : c.danger)),
        ],
      ]),
    );
  }
}
