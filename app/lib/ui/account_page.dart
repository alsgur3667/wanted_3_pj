import 'package:flutter/material.dart';

import '../state/chat_controller.dart';
import 'theme.dart';

/// 데모 계정 공용 비밀번호. 비밀이 아니다: 아래 «○○로 보기» 버튼이 채워 넣는 시연용 값이다(호스트 store.DEMO_PASSWORD와 같다).
const demoPassword = 'demo1234';

/// 시작 화면: 로그인. 왼쪽은 아이디 · 비밀번호, 오른쪽은 데모 계정 버튼(누르면 그 계정의 아이디 · 비밀번호로 바뀐다).
class LoginPage extends StatefulWidget {
  const LoginPage({super.key, required this.ctrl});

  final ChatController ctrl;

  @override
  State<LoginPage> createState() => _LoginPageState();
}

class _LoginPageState extends State<LoginPage> {
  final id = TextEditingController();
  final password = TextEditingController();
  String? error;
  bool busy = false;

  @override
  void dispose() {
    id.dispose();
    password.dispose();
    super.dispose();
  }

  void _fill(Map<String, dynamic> account) => setState(() {
        id.text = account['id'] as String;
        password.text = demoPassword;
        error = null;
      });

  Future<void> _login() async {
    setState(() => busy = true);
    final message = await widget.ctrl.login(id.text.trim(), password.text);
    if (mounted) {
      setState(() {
        error = message;
        busy = false;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final ctrl = widget.ctrl;
    return Center(
      child: SingleChildScrollView(
        padding: const EdgeInsets.all(24),
        child: Column(mainAxisSize: MainAxisSize.min, children: [
          Image.asset('assets/logo.png', width: 88, height: 88),
          const SizedBox(height: 12),
          Text.rich(
            TextSpan(children: [
              TextSpan(text: 'AI ', style: TextStyle(color: c.text)),
              TextSpan(text: 'Agency', style: TextStyle(color: c.accent)),
            ]),
            style: const TextStyle(fontSize: 34, fontWeight: FontWeight.w800, letterSpacing: -0.5),
          ),
          const SizedBox(height: 8),
          Text('팀 전담 AI 매니저에 로그인', style: TextStyle(fontSize: 17, color: c.muted)),
          const SizedBox(height: 28),
          if (!ctrl.connected) ...[
            Text(ctrl.hostMessage ?? (ctrl.checking ? '호스트에 연결하는 중…' : '호스트에 연결되지 않았어요 — run_host.bat을 실행했는지 확인해 주세요'),
                style: TextStyle(color: c.danger)),
            if (ctrl.hostLogTail != null)
              TextButton(
                onPressed: () => showDialog<void>(
                  context: context,
                  builder: (_) => AlertDialog(
                    title: const Text('호스트 기록'),
                    content: SizedBox(width: 640, child: SingleChildScrollView(child: SelectableText(ctrl.hostLogTail!))),
                  ),
                ),
                child: const Text('자세히'),
              ),
            TextButton(onPressed: ctrl.checking ? null : ctrl.checkHost, child: const Text('다시 시도')),
          ] else
            Wrap(spacing: 20, runSpacing: 20, crossAxisAlignment: WrapCrossAlignment.start, children: [
              _Panel(
                width: 340,
                child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                  Text('로그인', style: TextStyle(fontSize: 17, fontWeight: FontWeight.w800, color: c.text)),
                  const SizedBox(height: 16),
                  TextField(
                    controller: id,
                    decoration: const InputDecoration(labelText: '아이디', border: OutlineInputBorder(), isDense: true),
                    onSubmitted: (_) => _login(),
                  ),
                  const SizedBox(height: 12),
                  TextField(
                    controller: password,
                    obscureText: true,
                    decoration: const InputDecoration(labelText: '비밀번호', border: OutlineInputBorder(), isDense: true),
                    onSubmitted: (_) => _login(),
                  ),
                  if (error != null) ...[
                    const SizedBox(height: 10),
                    Text(error!, style: TextStyle(fontSize: 13, color: c.danger)),
                  ],
                  const SizedBox(height: 16),
                  FilledButton(
                    style: FilledButton.styleFrom(
                        backgroundColor: c.text, foregroundColor: c.background, padding: const EdgeInsets.symmetric(vertical: 14)),
                    onPressed: busy ? null : _login,
                    child: const Text('로그인'),
                  ),
                ]),
              ),
              _Panel(
                width: 300,
                child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                  Text('데모 계정으로 보기', style: TextStyle(fontSize: 17, fontWeight: FontWeight.w800, color: c.text)),
                  const SizedBox(height: 4),
                  Text('누르면 그 계정의 아이디 · 비밀번호가 채워져요', style: TextStyle(fontSize: 12.5, color: c.muted)),
                  const SizedBox(height: 12),
                  for (final a in ctrl.accounts)
                    Padding(
                      padding: const EdgeInsets.only(bottom: 8),
                      child: OutlinedButton(
                        style: OutlinedButton.styleFrom(
                          alignment: Alignment.centerLeft,
                          padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 12),
                          side: BorderSide(color: id.text == a['id'] ? c.accent : c.border, width: id.text == a['id'] ? 2 : 1),
                        ),
                        onPressed: () => _fill(a),
                        child: Row(children: [
                          Text(viewLabel(a), style: TextStyle(fontSize: 14, fontWeight: FontWeight.w700, color: c.text)),
                          const Spacer(),
                          Text(a['name'] as String, style: TextStyle(fontSize: 13, color: c.muted)),
                          const SizedBox(width: 8),
                          RoleBadge(role: a['role'] as String),
                        ]),
                      ),
                    ),
                ]),
              ),
            ]),
          const SizedBox(height: 20),
          Text('시연용 데모 계정이에요', style: TextStyle(fontSize: 12.5, color: c.muted)),
        ]),
      ),
    );
  }
}

/// «개발자로 보기», «기획자로 보기», «디자이너로 보기». 역할이 없는 계정(우리 팀)은 «○○ 계정»
String viewLabel(Map<String, dynamic> account) {
  const titles = {'개발': '개발자로 보기', '기획': '기획자로 보기', '디자인': '디자이너로 보기'};
  return titles[account['title']] ?? '${account['name']} 계정';
}

class _Panel extends StatelessWidget {
  const _Panel({required this.width, required this.child});

  final double width;
  final Widget child;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    return Container(
      width: width,
      padding: const EdgeInsets.all(20),
      decoration: BoxDecoration(color: c.card, border: Border.all(color: c.border), borderRadius: BorderRadius.circular(16)),
      child: child,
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
