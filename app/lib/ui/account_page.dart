import 'package:flutter/material.dart';

import '../state/chat_controller.dart';
import 'theme.dart';

/// 시작 화면: 데모 계정 고르기. 비밀번호 없이 사람을 고르면 들어간다(시연용).
class AccountPage extends StatelessWidget {
  const AccountPage({super.key, required this.ctrl});

  final ChatController ctrl;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    return Center(
      child: SingleChildScrollView(
        padding: const EdgeInsets.all(24),
        child: Column(mainAxisSize: MainAxisSize.min, children: [
          Text.rich(
            TextSpan(children: [
              TextSpan(text: 'AI ', style: TextStyle(color: c.text)),
              TextSpan(text: 'Agency', style: TextStyle(color: c.accent)),
            ]),
            style: const TextStyle(fontSize: 34, fontWeight: FontWeight.w800, letterSpacing: -0.5),
          ),
          const SizedBox(height: 8),
          Text('누구로 들어갈까요?', style: TextStyle(fontSize: 18, color: c.muted)),
          const SizedBox(height: 28),
          if (!ctrl.connected) ...[
            Text(ctrl.checking ? '호스트에 연결하는 중…' : '호스트에 연결되지 않았어요 — run_host.bat을 실행했는지 확인해 주세요',
                style: TextStyle(color: c.danger)),
            TextButton(onPressed: ctrl.checking ? null : ctrl.checkHost, child: const Text('다시 시도')),
          ] else
            Wrap(spacing: 16, runSpacing: 16, alignment: WrapAlignment.center, children: [
              for (final a in ctrl.accounts) _AccountCard(account: a, onTap: () => ctrl.chooseAccount(a['id'] as String)),
            ]),
          const SizedBox(height: 24),
          Text('데모 계정이에요 · 비밀번호 없이 골라서 들어가요', style: TextStyle(fontSize: 12.5, color: c.muted)),
        ]),
      ),
    );
  }
}

class _AccountCard extends StatelessWidget {
  const _AccountCard({required this.account, required this.onTap});

  final Map<String, dynamic> account;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final name = account['name'] as String;
    return Material(
      color: c.card,
      borderRadius: BorderRadius.circular(16),
      child: InkWell(
        borderRadius: BorderRadius.circular(16),
        onTap: onTap,
        child: Container(
          width: 180,
          padding: const EdgeInsets.symmetric(vertical: 22, horizontal: 16),
          decoration: BoxDecoration(border: Border.all(color: c.border), borderRadius: BorderRadius.circular(16)),
          child: Column(children: [
            CircleAvatar(
              radius: 26,
              backgroundColor: roleColor(context, account['role'] as String).withValues(alpha: 0.16),
              child: Text(name.characters.first,
                  style: TextStyle(fontSize: 20, fontWeight: FontWeight.w800, color: roleColor(context, account['role'] as String))),
            ),
            const SizedBox(height: 12),
            Text(name, style: TextStyle(fontSize: 17, fontWeight: FontWeight.w800, color: c.text)),
            const SizedBox(height: 6),
            RoleBadge(role: account['role'] as String, title: account['title'] as String?),
          ]),
        ),
      ),
    );
  }
}

Color roleColor(BuildContext context, String role) => role == 'dev' ? context.colors.accent : const Color(0xFF1E9C8D);

/// «개발자 · 개발», «비개발자 · 기획» 같은 작은 표시
class RoleBadge extends StatelessWidget {
  const RoleBadge({super.key, required this.role, this.title});

  final String role;
  final String? title;

  @override
  Widget build(BuildContext context) {
    final tone = roleColor(context, role);
    final label = role == 'dev' ? '개발자' : '비개발자';
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 7, vertical: 2),
      decoration: BoxDecoration(color: tone.withValues(alpha: 0.14), borderRadius: BorderRadius.circular(6)),
      child: Text(title == null || title!.isEmpty ? label : '$label · $title',
          style: TextStyle(fontSize: 11, fontWeight: FontWeight.w700, color: tone)),
    );
  }
}
