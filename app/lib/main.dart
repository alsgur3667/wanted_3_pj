import 'package:flutter/material.dart';

import 'api/host_client.dart';
import 'state/chat_controller.dart';
import 'ui/home_page.dart';
import 'ui/settings_page.dart';
import 'ui/theme.dart';

void main() {
  runApp(AgentDesktopApp(controller: ChatController(HostClient())));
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
        home: HomePage(
          controller: controller,
          openSettings: (context) => Navigator.of(context).push(
            MaterialPageRoute<void>(
              builder: (_) => SettingsPage(
                client: controller.client,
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
