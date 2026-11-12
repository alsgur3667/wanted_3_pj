import 'package:flutter/material.dart';

import 'api/host_client.dart';
import 'host/host_supervisor.dart';
import 'state/chat_controller.dart';
import 'third_party_licenses.dart';
import 'ui/selection.dart';
import 'ui/home_page.dart';
import 'ui/settings_page.dart';
import 'ui/theme.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  registerThirdPartyLicenses();
  // 팀 호스트(HOST_URL)와 내 PC 호스트(LOCAL_HOST_URL)가 다르면 둘을 나눠 쓴다. 기본은 둘 다 127.0.0.1:8765
  final localUrl = await pickLocalUrl(HostClient.localUrl, HostSupervisor.probeUrl);
  final same = HostClient.localUrl == HostClient.defaultUrl;
  final local = HostClient(baseUrl: localUrl);
  final team = same ? local : HostClient();
  // 내 PC 호스트는 앱이 켠다. 이미 떠 있으면 그대로 쓴다
  runApp(AgentDesktopApp(controller: ChatController(team, local: local, supervisor: HostSupervisor.forDesktop(localUrl))));
}

class AgentDesktopApp extends StatelessWidget {
  const AgentDesktopApp({super.key, required this.controller});

  final ChatController controller;

  @override
  Widget build(BuildContext context) {
    return ValueListenableBuilder(
      valueListenable: controller.theme,
      builder: (context, mode, _) => MaterialApp(
        title: 'AI Agency',
        debugShowCheckedModeBanner: false,
        theme: buildTheme(Brightness.light),
        darkTheme: buildTheme(Brightness.dark),
        themeMode: mode,
        builder: appBuilder, // 어느 화면 · 대화상자든 글을 끌어서 복사한다(11/11)
        home: HomePage(
          controller: controller,
          openSettings: (context) => Navigator.of(context).push(
            MaterialPageRoute<void>(
              builder: (_) => SettingsPage(
                client: controller.local, // 직원 설정(파일 정리 폴더 등)은 내 PC 호스트
                presetId: controller.currentPresetId,
                ctrl: controller,
              ),
            ),
          ),
        ),
      ),
    );
  }
}
