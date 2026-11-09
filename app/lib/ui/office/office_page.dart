import 'dart:async';

import 'package:flutter/material.dart';

import '../../state/office_controller.dart';
import '../../state/office_model.dart';
import '../../state/seat_assignment.dart';
import '../theme.dart';
import 'name_tag_painter.dart';
import 'office_actor_card.dart';
import 'office_b_bottom.dart';
import 'office_b_top.dart';
import 'office_header_bar.dart';
import 'office_painter.dart';
import 'office_plan.dart' show OfficeScene;
import 'office_status_board.dart';
import 'office_text.dart' show officeKickerStyle;

/// 사무실 화면. 맨 위에 머리줄 · 선택줄, 방 위에 제목 · 안내 글을 겹친다.
class OfficePage extends StatefulWidget {
  const OfficePage({
    super.key,
    required this.ctrl,
    this.onOpenIssue,
    this.onOpenDashboard,
  });

  final OfficeController ctrl;

  /// «자동화 대시보드» 링크를 눌렀을 때 자동화 화면을 여는 콜백.
  final VoidCallback? onOpenDashboard;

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
    return LayoutBuilder(
      builder: (context, outer) {
        final narrow = outer.maxWidth < 900;
        return ListenableBuilder(
          listenable: ctrl,
          builder: (context, _) {
            final b = ctrl.layout == 'b';
            return Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                OfficeHeaderBar(
                  ctrl: ctrl,
                  onOpenDashboard: widget.onOpenDashboard,
                ),
                OfficeSelectBar(ctrl: ctrl),
                Expanded(
                  child: Padding(
                    padding: const EdgeInsets.all(20),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        Expanded(
                          child: b
                              ? SingleChildScrollView(
                                  key: const Key('office-b-body'),
                                  child: Column(
                                    crossAxisAlignment:
                                        CrossAxisAlignment.stretch,
                                    children: [
                                      OfficeBTitle(ctrl: ctrl),
                                      const SizedBox(height: 16),
                                      OfficeStatCards(
                                        ctrl: ctrl,
                                        columns: narrow ? 2 : 4,
                                      ),
                                      const SizedBox(height: 16),
                                      SizedBox(
                                        height: 620,
                                        child: _Room(
                                          ctrl: ctrl,
                                          onOpenIssue: widget.onOpenIssue,
                                        ),
                                      ),
                                      const SizedBox(height: 12),
                                      OfficeChipRow(ctrl: ctrl),
                                      const SizedBox(height: 16),
                                      OfficeOpsPanel(ctrl: ctrl),
                                      const SizedBox(height: 16),
                                      OfficeHistoryPanel(
                                        ctrl: ctrl,
                                        onOpenIssue: widget.onOpenIssue,
                                      ),
                                    ],
                                  ),
                                )
                              : narrow
                              ? SingleChildScrollView(
                                  key: const Key('office-a-body'),
                                  child: Column(
                                    crossAxisAlignment:
                                        CrossAxisAlignment.stretch,
                                    children: [
                                      SizedBox(
                                        height: 480,
                                        child: _Room(
                                          ctrl: ctrl,
                                          onOpenIssue: widget.onOpenIssue,
                                        ),
                                      ),
                                      const SizedBox(height: 12),
                                      Container(
                                        key: const Key('office-status-panel'),
                                        padding: const EdgeInsets.all(14),
                                        decoration: _panel(c),
                                        child: OfficeStatusBoard(ctrl: ctrl),
                                      ),
                                    ],
                                  ),
                                )
                              : Row(
                                  crossAxisAlignment:
                                      CrossAxisAlignment.stretch,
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
                                      child: OfficeStatusBoard(ctrl: ctrl),
                                    ),
                                  ],
                                ),
                        ),
                      ],
                    ),
                  ),
                ),
              ],
            );
          },
        );
      },
    );
  }

  BoxDecoration _panel(AppColors c) => BoxDecoration(
    color: c.sidebar,
    borderRadius: BorderRadius.circular(10),
    border: Border.all(color: c.border),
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
    return DecoratedBox(
      position: DecorationPosition.foreground,
      decoration: BoxDecoration(
        borderRadius: BorderRadius.circular(10),
        border: Border.all(color: c.border),
      ),
      child: ClipRRect(
        borderRadius: BorderRadius.circular(10),
        child: ColoredBox(
          color: _bg,
          child: Stack(
            children: [
              Positioned.fill(
                child: LayoutBuilder(
                  builder: (context, box) {
                    final painter = _painter(
                      byDesk,
                      standing,
                      scene,
                      ctrl.seats.roleByDesk,
                    );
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
              Positioned.fill(
                child: LayoutBuilder(
                  builder: (context, box) {
                    final painter = _painter(
                      byDesk,
                      standing,
                      scene,
                      ctrl.seats.roleByDesk,
                    );
                    return Stack(
                      children: [
                        for (final t in painter.actorTargets(box.biggest))
                          if (t.standing
                              ? standing[t.index] != null
                              : byDesk[t.index] != null)
                            _target(t, byDesk, standing, scene),
                      ],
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
                      style: officeKickerStyle(c.muted),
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
                  top: 24,
                  bottom: 24,
                  child: Align(
                    alignment: Alignment.bottomRight,
                    child: OfficeActorCard(
                      seat: sel.seat,
                      role: sel.role,
                      onOpenHistory: onOpenIssue,
                    ),
                  ),
                ),
            ],
          ),
        ),
      ),
    );
  }

  Widget _target(
    ({bool standing, int index, Rect rect}) t,
    Map<int, Seat> byDesk,
    Map<int, StandingSeat> standing,
    OfficeScene scene,
  ) {
    final Seat seat;
    final OfficeRole role;
    if (t.standing) {
      seat = standing[t.index]!.seat;
      role = standing[t.index]!.role;
    } else {
      seat = byDesk[t.index]!;
      role = ctrl.seats.roleByDesk[t.index] ?? scene.desks[t.index].role;
    }
    final issue = seat.number != null ? '#${seat.number}' : '없음';
    final label =
        '${actorName(role, seat.number)}, 이슈 $issue, ${seat.status.label}';
    return Positioned.fromRect(
      rect: t.rect,
      child: Semantics(
        container: true,
        button: true,
        label: label,
        onTap: () => _selectSeat(seat),
        excludeSemantics: true,
        child: GestureDetector(
          behavior: HitTestBehavior.opaque,
          onTap: () => _selectSeat(seat),
        ),
      ),
    );
  }

  void _selectSeat(Seat? seat) {
    if (seat == null) {
      ctrl.select(null);
    } else if (seat.job != null) {
      ctrl.select(seat.job);
    } else {
      ctrl.selectKey(seat.sessionKey);
    }
  }

  OfficeRoomPainter _painter(
    Map<int, Seat> byDesk,
    Map<int, StandingSeat> standing,
    OfficeScene scene,
    Map<int, OfficeRole> roleByDesk,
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
              roleByDesk[e.key] ?? scene.desks[e.key].role,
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
    _selectSeat(seat);
  }
}
