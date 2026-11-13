import 'dart:io';

import 'package:flutter/material.dart';

import 'api/host_client.dart';
import 'host/host_supervisor.dart';
import 'platform/app_settings.dart';
import 'platform/exit_flow.dart';
import 'platform/window_channel.dart';
import 'state/chat_controller.dart';
import 'third_party_licenses.dart';
import 'ui/exit_dialog.dart';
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
  final settings = AppSettings(path: Platform.isWindows ? AppSettings.defaultPath(Platform.environment) : null)..load();
  final navigator = GlobalKey<NavigatorState>();
  if (Platform.isWindows) {
    // 창을 닫으면 알림 영역에 남고, «종료» 면 자동화 작업을 멈춘 뒤 끝낸다(11/13)
    final window = NativeWindow();
    final flow = ExitFlow(
      window: window,
      settings: settings,
      pauseAll: local.pauseAll,
      runningCount: () async => ((await local.automationHome())['running'] as List?)?.length ?? 0,
      confirm: (running) async {
        final context = navigator.currentContext;
        return context == null || await confirmExit(context, running);
      },
    );
    window.listen(onClose: flow.onClose, onQuit: flow.onQuit);
  }
  // 내 PC 호스트는 앱이 켠다. 이미 떠 있으면 그대로 쓴다
  runApp(AgentDesktopApp(
    controller: ChatController(team, local: local, supervisor: HostSupervisor.forDesktop(localUrl)),
    settings: Platform.isWindows ? settings : null,
    navigatorKey: navigator,
  ));
}

class AgentDesktopApp extends StatelessWidget {
  const AgentDesktopApp({super.key, required this.controller, this.settings, this.navigatorKey});

  final ChatController controller;

  /// 이 PC 의 앱 설정. 윈도우에서만 있다
  final AppSettings? settings;
  final GlobalKey<NavigatorState>? navigatorKey;

  @override
  Widget build(BuildContext context) {
    return ValueListenableBuilder(
      valueListenable: controller.theme,
      builder: (context, mode, _) => MaterialApp(
        title: 'AI Agency',
        navigatorKey: navigatorKey,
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
                app: settings,
              ),
            ),
          ),
        ),
      ),
    );
  }
}
