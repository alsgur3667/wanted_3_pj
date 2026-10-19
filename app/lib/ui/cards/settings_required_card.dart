import 'package:flutter/material.dart';

import '../../state/timeline.dart';
import '../theme.dart';

class SettingsRequiredCardView extends StatelessWidget {
  const SettingsRequiredCardView({super.key, required this.card, required this.agentName, required this.onOpenSettings});

  final SettingsCard card;
  final String agentName;
  final VoidCallback onOpenSettings;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    return Container(
      margin: const EdgeInsets.symmetric(vertical: 6),
      padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
      decoration: BoxDecoration(
        color: c.card,
        border: Border.all(color: c.border),
        borderRadius: BorderRadius.circular(12),
      ),
      child: Row(children: [
        Icon(Icons.tune, size: 16, color: c.muted),
        const SizedBox(width: 8),
        Expanded(child: Text('$agentName 설정이 필요해요', style: TextStyle(color: c.text, fontSize: 13.5))),
        TextButton(onPressed: onOpenSettings, child: const Text('설정 열기')),
      ]),
    );
  }
}
