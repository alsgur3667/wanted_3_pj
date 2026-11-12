import 'dart:math' as math;
import 'package:flutter/scheduler.dart';

import 'office_clock.dart';
import 'office_stage.dart';
import 'dart:async';

import 'package:flutter/material.dart';

import '../glass.dart';
import '../../state/office_controller.dart';
import '../../state/office_model.dart';
import '../../state/seat_assignment.dart';
import '../theme.dart';
import 'name_tag_painter.dart';
import 'office_actor_card.dart';
import 'office_b_bottom.dart';
import 'office_b_top.dart';
import 'office_painter.dart';
import 'office_plan.dart' show OfficeScene;
import 'office_status_board.dart';
import 'office_text.dart' show officeKickerStyle;

/// 사무실 화면. 자동화 작업의 «사무실» 탭 본문이다(11/10). 방 위에 제목 · 안내 글을 겹친다.
/// 머리(제목 · 탭 · 배치 선택)는 자동화 작업 화면이 그린다.
class OfficePage extends StatefulWidget {
  const OfficePage({
    super.key,
    required this.ctrl,
    this.onOpenIssue,
    this.active = false,
    this.seed,
  });

  final OfficeController ctrl;

  /// 연출 난수의 씨앗. 없으면 열 때마다 새로 뽑아 쉬는 직원의 첫 자리가 매번 달라진다(11/11). 시험은 값을 넣어 고정한다
  final int? seed;

  /// 사무실이 화면에 보이는 탭인가. 참일 때만 연출 시계가 돈다(11/11). 다른 곳에 끼워 쓰면 기본은 멈춘 그림이다
  final bool active;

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
                                          active: widget.active,
                                          seed: widget.seed,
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
                                          active: widget.active,
                                          seed: widget.seed,
                                        ),
                                      ),
                                      const SizedBox(height: 12),
                                      Container(
                                        key: const Key('office-status-panel'),
                                        padding: const EdgeInsets.all(14),
                                        decoration: _panel(context),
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
                                        active: widget.active,
                                        seed: widget.seed,
                                      ),
                                    ),
                                    const SizedBox(width: 12),
                                    Container(
                                      key: const Key('office-status-panel'),
                                      width: 320,
                                      padding: const EdgeInsets.all(14),
                                      decoration: _panel(context),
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

  Decoration _panel(BuildContext context) => glass(context, radius: 10);
}

/// 방 그림과 연출 시계. 사무실 탭이 보이고(active), «움직임 줄이기» 가 꺼져 있고, «연출 재생» 일 때만 시계가 돈다(11/11)
class _Room extends StatefulWidget {
  const _Room({required this.ctrl, this.onOpenIssue, this.active = false, this.seed});

  final OfficeController ctrl;
  final void Function(int number, String job, String title)? onOpenIssue;
  final bool active;
  final int? seed;

  @override
  State<_Room> createState() => _RoomState();
}

class _RoomState extends State<_Room> with SingleTickerProviderStateMixin {
  final _clock = OfficeClock();

  /// 사람이 어디서 무엇을 하는지(11/11). 명단은 컨트롤러가 정하고, 이 상태는 시계에 맞춰 움직인다.
  late final OfficeStage _stage = OfficeStage(widget.ctrl.scene, seed: widget.seed ?? math.Random().nextInt(1 << 31));
  late final Ticker _ticker = createTicker(_onTick);
  Duration _last = Duration.zero;

  @override
  void initState() {
    super.initState();
    widget.ctrl.addListener(_sync);
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    _sync();
  }

  @override
  void didUpdateWidget(_Room old) {
    super.didUpdateWidget(old);
    if (old.ctrl != widget.ctrl) {
      old.ctrl.removeListener(_sync);
      widget.ctrl.addListener(_sync);
    }
    _sync();
  }

  bool get _shouldRun => widget.active && widget.ctrl.motion && !(MediaQuery.maybeOf(context)?.disableAnimations ?? false);

  void _sync() {
    if (!mounted) return;
    if (widget.ctrl.loaded) _stage.update(widget.ctrl.lastSnapshot, widget.ctrl.seats, _clock.seconds); // 명단을 다 읽은 뒤에만(최종 검토 2)
    if (_shouldRun) {
      if (!_ticker.isActive) {
        _last = Duration.zero;
        _ticker.start();
      }
    } else if (_ticker.isActive) {
      _ticker.stop();
    }
    if (!_ticker.isActive) _stage.settle(_clock.seconds); // 움직이지 않을 때는 걷지 않고 바로 자리에 둔다
  }

  void _onTick(Duration elapsed) {
    final dt = (elapsed - _last).inMicroseconds / 1e6;
    _last = elapsed;
    final step = _clock.advance(dt);
    if (step > 0) _stage.step(step, _clock.seconds);
  }

  @override
  void dispose() {
    widget.ctrl.removeListener(_sync);
    _ticker.dispose();
    _clock.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => _RoomView(ctrl: widget.ctrl, onOpenIssue: widget.onOpenIssue, clock: _clock, stage: _stage);
}

class _RoomView extends StatelessWidget {
  const _RoomView({required this.ctrl, this.onOpenIssue, required this.clock, required this.stage});

  final OfficeController ctrl;
  final void Function(int number, String job, String title)? onOpenIssue;
  final OfficeClock clock;
  final OfficeStage stage;

  static const _bg = Color(0xFF121318);
  static const _titleInset = 72.0;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final byDesk = ctrl.seats.byDesk;
    final standing = ctrl.seats.standing;
    final scene = ctrl.scene;
    return DecoratedBox(
      decoration: glass(context, radius: 10),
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
                    // 사람 몸 영역(누르기 · 화면 읽기 도구). 영역이 정수 픽셀만큼이라도 바뀔 때만 다시 만든다(최종 검토 4)
                    return _ActorTargets(painter: painter, size: box.biggest, clock: clock, itemBuilder: _actorTarget);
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

  Widget _actorTarget(ActorView a, Rect rect) {
    final seat = a.seat;
    final issue = seat.number != null ? '#${seat.number}' : '없음';
    final idle = a.status == SeatStatus.idle && a.key.startsWith('staff:'); // 쉬는 직원은 역할만 · «마지막 이슈»(11/11 상주 직원)
    return Positioned.fromRect(
      key: ValueKey('office-target-${a.key}'), // 사람이 빠져도 다른 사람 영역이 자리를 물려받지 않게
      rect: rect,
      child: Semantics(
        container: true,
        button: true,
        label: '${seatActorName(a.status, a.role, seat.number, a.key)}, ${idle ? '마지막 이슈' : '이슈'} $issue, ${a.status.label}',
        onTap: () => _selectSeat(seat),
        excludeSemantics: true,
        child: GestureDetector(behavior: HitTestBehavior.opaque, onTap: () => _selectSeat(seat)),
      ),
    );
  }

  void _selectSeat(Seat? seat) {
    if (seat == null) {
      ctrl.select(null);
    } else {
      // 사람 키로 고른다. 작업으로 고르면 쉬는 직원의 마지막 이슈를 지금 일하는 다른 직원이 가로챈다(11/11 상주 직원)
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
      clock: clock,
      stage: stage,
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
    final key = painter.hitActorKey(pos, size);
    final Seat? seat = key == null ? null : stage.actors.where((a) => a.key == key).firstOrNull?.seat;
    _selectSeat(seat);
  }
}


/// 시험용: 사람 영역 층을 다시 만든 횟수.
int debugActorTargetBuilds = 0;

/// 사람 몸 영역 층(11/11 최종 검토 4). 시계가 갈 때마다 영역을 계산하되, 정수 픽셀로 맞춘 영역 · 상태가 바뀔 때만 다시 만든다.
/// 아무도 걷지 않고 타자만 칠 때는 위젯 · 화면 읽기 정보를 다시 보내지 않는다.
class _ActorTargets extends StatefulWidget {
  const _ActorTargets({required this.painter, required this.size, required this.clock, required this.itemBuilder});

  final OfficeRoomPainter painter;
  final Size size;
  final OfficeClock clock;
  final Widget Function(ActorView a, Rect rect) itemBuilder;

  @override
  State<_ActorTargets> createState() => _ActorTargetsState();
}

class _ActorTargetsState extends State<_ActorTargets> {
  List<(ActorView, Rect)> _items = const [];
  String _sig = '';

  @override
  void initState() {
    super.initState();
    widget.clock.addListener(_check);
    _compute();
  }

  @override
  void didUpdateWidget(_ActorTargets old) {
    super.didUpdateWidget(old);
    if (old.clock != widget.clock) {
      old.clock.removeListener(_check);
      widget.clock.addListener(_check);
    }
    _compute();
  }

  bool _compute() {
    Rect px(Rect r) => Rect.fromLTRB(r.left.roundToDouble(), r.top.roundToDouble(), r.right.roundToDouble(), r.bottom.roundToDouble());
    final items = [for (final (a, r) in widget.painter.actorRects(widget.size)) (a, px(r))];
    final sig = [for (final (a, r) in items) '${a.key}:${a.status.index}:${r.left},${r.top},${r.right},${r.bottom}'].join('|');
    if (sig == _sig) return false;
    _items = items;
    _sig = sig;
    return true;
  }

  void _check() {
    if (_compute() && mounted) setState(() {});
  }

  @override
  void dispose() {
    widget.clock.removeListener(_check);
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    debugActorTargetBuilds++;
    return Stack(children: [for (final (a, rect) in _items) widget.itemBuilder(a, rect)]);
  }
}
