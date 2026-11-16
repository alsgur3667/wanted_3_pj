import 'dart:async';
import 'dart:io';

import 'package:flutter/material.dart';

import '../platform/folder_opener.dart';
import '../state/chat_controller.dart';
import 'glass.dart';
import 'theme.dart';

/// 데모 계정 공용 비밀번호. 비밀이 아니다: 아래 «○○로 보기» 버튼이 채워 넣는 시연용 값이다(호스트 store.DEMO_PASSWORD와 같다).
const demoPassword = 'demo1234';

/// 시작 화면: 로그인. 왼쪽은 아이디 · 비밀번호와 «로컬로 사용하기», 오른쪽은 데모 계정 버튼(시연 빌드만).
/// 11/09: 데모 계정(지수 · 현우 · 서연)은 시연용이라 평소 빌드에서는 숨긴다. 팀 서버가 꺼져 있으면 로그인을 잠그고
/// 로그인 없이 이 PC 호스트만 쓰는 «로컬로 사용하기»를 주 버튼으로 둔다.
class LoginPage extends StatefulWidget {
  const LoginPage({super.key, required this.ctrl, this.demoAccounts = false});

  final ChatController ctrl;

  /// 데모 계정 버튼과 «시연용 데모 계정이에요» 안내를 보일지(시연 빌드)
  final bool demoAccounts;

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

  Future<void> _useLocal() async {
    setState(() => busy = true);
    final message = await widget.ctrl.useLocal();
    if (mounted) {
      setState(() {
        error = message;
        busy = false;
      });
    }
  }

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
    // 팀 서버 주소를 받았는데 닿지 않는다: 로그인은 잠그고 로컬로 쓰게 한다
    final teamDown = ctrl.hasTeamServer && ctrl.teamOnline == false;
    final buttonStyle = FilledButton.styleFrom(
        backgroundColor: c.text, foregroundColor: c.background, padding: const EdgeInsets.symmetric(vertical: 14));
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
          if (!ctrl.localOnline) ...[
            Text(ctrl.hostMessage ?? (ctrl.checking ? '호스트에 연결하는 중…' : '호스트에 연결되지 않았어요 — run_host.bat을 실행했는지 확인해 주세요'),
                style: TextStyle(color: c.danger)),
            if (ctrl.hostLogTail != null)
              TextButton(
                onPressed: () => showDialog<void>(
                  context: context,
                  builder: (_) => AlertDialog(
                    title: const Text('호스트 기록'),
                    content: SizedBox(width: 640, child: SingleChildScrollView(child: Text(ctrl.hostLogTail!))),
                  ),
                ),
                child: const Text('자세히'),
              ),
            // 공유용 배포본(11/16): 호스트가 안 켜지면 설정에 못 들어가므로, 보낼 기록이 있는 폴더를 여기서 연다
            TextButton(
              key: const Key('host-log-folder'),
              onPressed: () {
                final folder = hostLogFolder(Platform.environment);
                // 호스트가 한 번도 안 켜졌으면 폴더가 없다. 없으면 탐색기가 «문서» 를 열어 헷갈리므로 만들어 둔다
                Directory(folder).createSync(recursive: true);
                unawaited(openFolder(folder));
              },
              child: const Text('기록 폴더 열기'),
            ),
            TextButton(onPressed: ctrl.checking ? null : ctrl.checkHost, child: const Text('다시 시도')),
          ] else ...[
            if (ctrl.hasTeamServer) ...[
              _TeamStatus(online: !teamDown, onRetry: ctrl.checking ? null : ctrl.checkHost),
              const SizedBox(height: 16),
            ],
            Wrap(spacing: 20, runSpacing: 20, crossAxisAlignment: WrapCrossAlignment.start, children: [
              _Panel(
                width: 340,
                child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                  Text('로그인', style: TextStyle(fontSize: 17, fontWeight: FontWeight.w800, color: c.text)),
                  if (teamDown) ...[
                    const SizedBox(height: 6),
                    Text('로그인하려면 팀 서버가 켜져 있어야 해요', style: TextStyle(fontSize: 12.5, color: c.muted)),
                  ],
                  const SizedBox(height: 16),
                  TextField(
                    controller: id,
                    enabled: !teamDown,
                    decoration: const InputDecoration(labelText: '아이디', border: OutlineInputBorder(), isDense: true),
                    onSubmitted: (_) => _login(),
                  ),
                  const SizedBox(height: 12),
                  TextField(
                    controller: password,
                    enabled: !teamDown,
                    obscureText: true,
                    decoration: const InputDecoration(labelText: '비밀번호', border: OutlineInputBorder(), isDense: true),
                    onSubmitted: (_) => _login(),
                  ),
                  if (error != null) ...[
                    const SizedBox(height: 10),
                    Text(error!, style: TextStyle(fontSize: 13, color: c.danger)),
                  ],
                  const SizedBox(height: 16),
                  FilledButton(style: buttonStyle, onPressed: busy || teamDown ? null : _login, child: const Text('로그인')),
                  const SizedBox(height: 14),
                  Row(children: [
                    Expanded(child: Divider(color: c.border)),
                    Padding(padding: const EdgeInsets.symmetric(horizontal: 10), child: Text('또는', style: TextStyle(fontSize: 12.5, color: c.muted))),
                    Expanded(child: Divider(color: c.border)),
                  ]),
                  const SizedBox(height: 14),
                  // 팀 서버가 꺼져 있으면 이것이 주 버튼이다
                  if (teamDown)
                    FilledButton(style: buttonStyle, onPressed: busy ? null : _useLocal, child: const Text('로컬로 사용하기'))
                  else
                    OutlinedButton(
                      style: OutlinedButton.styleFrom(padding: const EdgeInsets.symmetric(vertical: 14)),
                      onPressed: busy ? null : _useLocal,
                      child: const Text('로컬로 사용하기'),
                    ),
                  const SizedBox(height: 6),
                  Text('로그인 없이 이 PC 에서만 써요. 팀 채널 · 팀 채팅은 쓸 수 없어요',
                      textAlign: TextAlign.center, style: TextStyle(fontSize: 12, color: c.muted)),
                ]),
              ),
              if (widget.demoAccounts)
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
          ],
          if (widget.demoAccounts) ...[
            const SizedBox(height: 20),
            Text('시연용 데모 계정이에요', style: TextStyle(fontSize: 12.5, color: c.muted)),
          ],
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
    return Container(
      width: width,
      padding: const EdgeInsets.all(20),
      decoration: glass(context, radius: 16),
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
      decoration: glass(context, radius: 6, tint: tone, shadow: false),
      child: Text(title == null || title!.isEmpty ? label : '$label · $title',
          style: TextStyle(fontSize: 11, fontWeight: FontWeight.w700, color: tone)),
    );
  }
}

/// 로그인 화면 위쪽의 팀 서버 상태 한 줄. 닿지 않으면 다시 시도할 수 있다
class _TeamStatus extends StatelessWidget {
  const _TeamStatus({required this.online, required this.onRetry});

  final bool online;
  final VoidCallback? onRetry;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final color = online ? const Color(0xFF2E9D6A) : c.danger;
    return Row(mainAxisSize: MainAxisSize.min, children: [
      Icon(Icons.circle, size: 9, color: color),
      const SizedBox(width: 7),
      Text(online ? '팀 서버 연결됨' : '팀 서버에 연결되지 않았어요', style: TextStyle(fontSize: 13.5, color: online ? c.text : c.danger)),
      if (!online) ...[const SizedBox(width: 6), TextButton(onPressed: onRetry, child: const Text('다시 시도'))],
    ]);
  }
}
