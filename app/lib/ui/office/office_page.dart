import 'dart:async';

import 'package:flutter/material.dart';

import '../../state/office_controller.dart';
import '../../state/office_model.dart';
import '../../state/seat_assignment.dart';
import '../theme.dart';
import 'name_tag_painter.dart';
import 'office_actor_card.dart';
import 'office_painter.dart';
import 'office_plan.dart' show OfficeScene;

/// 사무실 화면. 위 줄에 배치 드롭다운, 방 위에 제목 · 안내 글을 겹친다.
class OfficePage extends StatefulWidget {
  const OfficePage({super.key, required this.ctrl, this.onOpenIssue});

  final OfficeController ctrl;

  /// «작업 이력 · 상세» 를 눌렀을 때 그 이슈의 기록 화면을 여는 콜백.
  final void Function(int number, String job, String title)? onOpenIssue;

  @override
  State<OfficePage> createState() => _OfficePageState();
}

class _OfficePageState extends State<OfficePage> {
  @override
  void initState() {
    super.initState();
    unawaited(widget.ctrl.open());
  }

  @override
  void dispose() {
    // 트리가 잠겨 있는 동안 알림을 보내지 않도록 한 박자 늦춘다
    final ctrl = widget.ctrl;
    scheduleMicrotask(ctrl.close);
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final ctrl = widget.ctrl;
    return ListenableBuilder(
      listenable: ctrl,
      builder: (context, _) {
        final b = ctrl.layout == 'b';
        return Padding(
          padding: const EdgeInsets.all(20),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Row(
                key: const Key('office-top-bar'),
                children: [
                  const Spacer(),
                  DropdownButton<String>(
                    key: const Key('office-layout-dropdown'),
                    value: b ? 'b' : 'a',
                    dropdownColor: c.card,
                    underline: const SizedBox.shrink(),
                    style: Theme.of(context).textTheme.bodyMedium
                        ?.copyWith(fontSize: 14, color: c.text),
                    items: const [
                      DropdownMenuItem(
                        value: 'a',
                        child: Text('A: 사무실 + 오른쪽 상황판'),
                      ),
                      DropdownMenuItem(
                        value: 'b',
                        child: Text('B: 위 숫자 카드 + 사무실 + 아래 상세'),
                      ),
                    ],
                    onChanged: (v) {
                      if (v != null) ctrl.setLayout(v);
                    },
                  ),
                ],
              ),
              const SizedBox(height: 12),
              Expanded(
                child: b
                    ? Column(
                        children: [
                          Row(
                            key: const Key('office-stat-cards'),
                            children: [
                              for (var i = 0; i < 4; i++)
                                Expanded(
                                  child: Container(
                                    height: 64,
                                    margin: EdgeInsets.only(
                                      right: i < 3 ? 12 : 0,
                                    ),
                                    decoration: _panel(c),
                                  ),
                                ),
                            ],
                          ),
                          const SizedBox(height: 12),
                          Expanded(
                            child: _Room(
                              ctrl: ctrl,
                              onOpenIssue: widget.onOpenIssue,
                            ),
                          ),
                          const SizedBox(height: 12),
                          Container(
                            key: const Key('office-detail-panel'),
                            height: 140,
                            width: double.infinity,
                            padding: const EdgeInsets.all(14),
                            decoration: _panel(c),
                            child: _heading(c, '상세'),
                          ),
                        ],
                      )
                    : Row(
                        children: [
                          Expanded(
                            child: _Room(
                              ctrl: ctrl,
                              onOpenIssue: widget.onOpenIssue,
                            ),
                          ),
                          const SizedBox(width: 12),
                          Container(
                            key: const Key('office-status-panel'),
                            width: 320,
                            padding: const EdgeInsets.all(14),
                            decoration: _panel(c),
                            child: _heading(c, '상황판'),
                          ),
                        ],
                      ),
              ),
            ],
          ),
        );
      },
    );
  }

  BoxDecoration _panel(AppColors c) => BoxDecoration(
    color: c.sidebar,
    borderRadius: BorderRadius.circular(10),
    border: Border.all(color: c.border),
  );

  Widget _heading(AppColors c, String t) => Align(
    alignment: Alignment.topLeft,
    child: Text(
      t,
      style: TextStyle(
        fontSize: 14,
        fontWeight: FontWeight.w700,
        color: c.muted,
      ),
    ),
  );
}

class _Room extends StatelessWidget {
  const _Room({required this.ctrl, this.onOpenIssue});

  final OfficeController ctrl;
  final void Function(int number, String job, String title)? onOpenIssue;

  static const _bg = Color(0xFF121318);
  static const _titleInset = 72.0;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final byDesk = ctrl.seats.byDesk;
    final standing = ctrl.seats.standing;
    final scene = ctrl.scene;
    return ClipRRect(
      borderRadius: BorderRadius.circular(10),
      child: ColoredBox(
        color: _bg,
        child: Stack(
          children: [
            Positioned.fill(
              child: LayoutBuilder(
                builder: (context, box) {
                  final painter = _painter(byDesk, standing, scene);
                  return GestureDetector(
                    behavior: HitTestBehavior.opaque,
                    onTapUp: (d) => _tap(
                      painter,
                      d.localPosition,
                      box.biggest,
                      byDesk,
                      standing,
                    ),
                    child: CustomPaint(
                      key: const Key('office-room-paint'),
                      painter: painter,
                      size: Size.infinite,
                    ),
                  );
                },
              ),
            ),
            Positioned(
              left: 24,
              top: 24,
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                mainAxisSize: MainAxisSize.min,
                children: [
                  Text(
                    '프로젝트 관측',
                    key: const Key('office-scene-kicker'),
                    style: TextStyle(
                      fontSize: 11,
                      fontWeight: FontWeight.w700,
                      letterSpacing: 2.2,
                      color: c.muted,
                    ),
                  ),
                  const SizedBox(height: 4),
                  Text(
                    '팀이 움직이는 공간',
                    key: const Key('office-scene-title'),
                    style: const TextStyle(
                      fontSize: 26,
                      fontWeight: FontWeight.w800,
                      color: Colors.white,
                    ),
                  ),
                ],
              ),
            ),
            Positioned(
              left: 24,
              bottom: 24,
              child: Text(
                '관측 전용 · 이동은 연출',
                key: const Key('office-scene-caption'),
                style: TextStyle(fontSize: 12, color: c.muted),
              ),
            ),
            if (ctrl.selectedSeat case final sel?)
              Positioned(
                right: 24,
                top: 0,
                bottom: 0,
                child: Center(
                  child: OfficeActorCard(
                    seat: sel.seat,
                    role: sel.role,
                    onClose: () => ctrl.select(null),
                    onOpenHistory: onOpenIssue,
                  ),
                ),
              ),
          ],
        ),
      ),
    );
  }

  OfficeRoomPainter _painter(
    Map<int, Seat> byDesk,
    Map<int, StandingSeat> standing,
    OfficeScene scene,
  ) {
    return OfficeRoomPainter(
      topInset: _titleInset,
      scene: scene,
      occupants: {
        for (final e in byDesk.entries) e.key: appearanceOf(e.value.sessionKey),
      },
      tags: {
        for (final e in byDesk.entries)
          e.key: OfficeNameTag(
            nameTagText(
              e.value.status,
              scene.desks[e.key].role,
              e.value.number,
            ),
            e.value.status,
          ),
      },
      sessionKeys: {for (final e in byDesk.entries) e.key: e.value.sessionKey},
      standOccupants: {
        for (final e in standing.entries)
          e.key: appearanceOf(e.value.seat.sessionKey),
      },
      standTags: {
        for (final e in standing.entries)
          e.key: OfficeNameTag(
            nameTagText(e.value.seat.status, e.value.role, e.value.seat.number),
            e.value.seat.status,
          ),
      },
      standKeys: {
        for (final e in standing.entries) e.key: e.value.seat.sessionKey,
      },
    );
  }

  void _tap(
    OfficeRoomPainter painter,
    Offset pos,
    Size size,
    Map<int, Seat> byDesk,
    Map<int, StandingSeat> standing,
  ) {
    final hit = painter.hitActor(pos, size);
    final Seat? seat = hit == null
        ? null
        : hit.standing
        ? standing[hit.index]?.seat
        : byDesk[hit.index];
    if (seat == null) {
      ctrl.select(null);
    } else if (seat.job != null) {
      ctrl.select(seat.job);
    } else {
      ctrl.selectKey(seat.sessionKey);
    }
  }
}
