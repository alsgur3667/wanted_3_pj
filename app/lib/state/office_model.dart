// 사무실 화면용 순수 모델. Flutter 에 의존하지 않는다.

const String limitWaitText = '사용 한도가 풀리기를 기다리는 중';

enum OfficeRole { chief, designer, acceptance, worker, reviewer, qa, arbiter }

extension OfficeRoleLabel on OfficeRole {
  String get label => switch (this) {
        OfficeRole.chief => '총괄',
        OfficeRole.designer => '설계자',
        OfficeRole.acceptance => '인수 시험',
        OfficeRole.worker => '작업자',
        OfficeRole.reviewer => '리뷰',
        OfficeRole.qa => 'QA',
        OfficeRole.arbiter => '판정자',
      };
}

OfficeRole roleOfStep(String? step) => switch (step) {
      'design' => OfficeRole.designer,
      'acceptance' => OfficeRole.acceptance,
      'review' => OfficeRole.reviewer,
      'qa' => OfficeRole.qa,
      'arbitrate' => OfficeRole.arbiter,
      _ => OfficeRole.worker,
    };

enum SeatStatus { working, blocked, waiting, limitWait, integrating }

extension SeatStatusLabel on SeatStatus {
  String get label => switch (this) {
        SeatStatus.working => '일하는 중',
        SeatStatus.blocked => '막힘',
        SeatStatus.waiting => '확인 대기',
        SeatStatus.limitWait => '한도 대기',
        SeatStatus.integrating => '통합 중',
      };
}

class Seat {
  const Seat({
    this.job,
    this.number,
    required this.title,
    required this.status,
    this.now = '',
  });
  final String? job;
  final int? number;
  final String title;
  final SeatStatus status;
  final String now;
}

class OfficeCounts {
  const OfficeCounts({
    this.running = 0,
    this.blocked = 0,
    this.waiting = 0,
    this.done = 0,
    this.total = 0,
  });
  final int running, blocked, waiting, done, total;
}

class OfficeSnapshot {
  const OfficeSnapshot(this.seats, this.counts);
  final Map<OfficeRole, List<Seat>> seats;
  final OfficeCounts counts;

  static Map<OfficeRole, List<Seat>> _empty() =>
      {for (final r in OfficeRole.values) r: <Seat>[]};

  factory OfficeSnapshot.from(
    Map<String, dynamic>? run,
    List<Map<String, dynamic>> directions,
  ) {
    final seats = _empty();
    if (run == null) return OfficeSnapshot(seats, const OfficeCounts());
    final issues = (run['issues'] as List? ?? const [])
        .whereType<Map>()
        .map((e) => Map<String, dynamic>.from(e))
        .where((e) => e['elsewhere'] != true)
        .toList();
    int count(bool Function(Map<String, dynamic>) f) => issues.where(f).length;
    final counts = OfficeCounts(
      running: count((e) =>
          e['state'] == 'running' ||
          (e['state'] == 'queued' && e['job'] != null)),
      blocked: count((e) => e['state'] == 'blocked'),
      waiting: count((e) => e['state'] == 'waiting'),
      done: count((e) => e['state'] == 'done'),
      total: issues.length,
    );
    if (run['alive'] != true) return OfficeSnapshot(seats, counts);

    for (final e in issues) {
      final state = e['state'];
      if (state != 'running' && state != 'blocked' && state != 'waiting') {
        continue;
      }
      final cur = e['current'];
      String? step = cur is Map ? cur['step'] as String? : null;
      if (step == null) {
        final ds = e['done_steps'];
        if (ds is List && ds.isNotEmpty) step = ds.last?.toString();
      }
      final now = (e['now'] ?? '').toString();
      final status = state == 'blocked'
          ? SeatStatus.blocked
          : state == 'waiting'
              ? SeatStatus.waiting
              : now == limitWaitText
                  ? SeatStatus.limitWait
                  : step == 'integrate'
                      ? SeatStatus.integrating
                      : SeatStatus.working;
      seats[roleOfStep(step)]!.add(Seat(
        job: e['job'] as String?,
        number: e['number'] as int?,
        title: (e['title'] ?? '').toString(),
        status: status,
        now: now,
      ));
    }
    for (final d in directions) {
      if (d['alive'] != 'dead' && d['waiting'] == null) {
        seats[OfficeRole.chief]!.add(Seat(
          title: (d['text'] ?? '').toString(),
          status: SeatStatus.working,
        ));
      }
    }
    return OfficeSnapshot(seats, counts);
  }
}
