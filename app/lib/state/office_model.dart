// 사무실 화면용 순수 모델. Flutter 에 의존하지 않는다.
import 'dart:convert';

const String limitWaitText = '사용 한도가 풀리기를 기다리는 중';

enum OfficeRole { chief, designer, acceptance, worker, reviewer, qa, arbiter }

extension OfficeRoleLabel on OfficeRole {
  String get label => switch (this) {
        OfficeRole.chief => '총괄',
        OfficeRole.designer => '설계자',
        OfficeRole.acceptance => '인수 시험',
        OfficeRole.worker => '작업자',
        OfficeRole.reviewer => '리뷰',
        OfficeRole.qa => '품질 확인',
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

enum SeatStatus { working, blocked, waiting, limitWait, integrating, idle }

extension SeatStatusLabel on SeatStatus {
  String get label => switch (this) {
        SeatStatus.working => '일하는 중',
        SeatStatus.blocked => '막힘',
        SeatStatus.waiting => '확인 대기',
        SeatStatus.idle => '쉬는 중',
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
    this.sessionKey = '',
    this.sessionId,
    this.observedAt,
  });
  final String? job;
  final int? number;
  final String title;
  final SeatStatus status;
  final String now;
  final String sessionKey;

  /// 자동화 API 의 session_id/session 원값. 없으면 null.
  final String? sessionId;

  /// current.at → started_at 순으로 찾은 시각 글자. 없으면 null.
  final String? observedAt;
}

String _sessionKeyOf(Map<String, dynamic> e, String? step) {
  for (final k in const ['session_id', 'session']) {
    final v = e[k];
    if (v != null && v.toString().isNotEmpty) return v.toString();
  }
  return '${e['job']}:${step ?? ''}';
}

String? _rawSessionId(Map<String, dynamic> e) {
  for (final k in const ['session_id', 'session']) {
    final v = e[k];
    if (v != null && v.toString().isNotEmpty) return v.toString();
  }
  return null;
}

String? _observedAtOf(Map<String, dynamic> e) {
  final cur = e['current'];
  final cand = [if (cur is Map) cur['at'], e['started_at']];
  for (final v in cand) {
    if (v != null && v.toString().isNotEmpty) return v.toString();
  }
  return null;
}

const int kBodyVariants = 4;
const int kHairVariants = 4;
const int kOutfitVariants = 6;

/// 세션 키로 정한 겉모습 번호. 0 <= 값 < 몸 × 머리 × 옷. 32비트 FNV-1a.
/// 직원(staff:역할)이 아닌 사람은 일곱 직원의 겉모습을 건너뛴다. 지원 인원이 직원과 똑같아 보이지 않게(11/11 상주 직원 설계 §4).
int appearanceOf(String sessionKey) {
  const total = kBodyVariants * kHairVariants * kOutfitVariants;
  var a = _fnv(sessionKey) % total;
  if (sessionKey.startsWith('staff:')) return a;
  while (_staffLooks.contains(a)) {
    a = (a + 1) % total;
  }
  return a;
}

int _fnv(String s) {
  var h = 0x811C9DC5;
  for (final b in utf8.encode(s)) {
    h = ((h ^ b) * 0x01000193) & 0xFFFFFFFF;
  }
  return h;
}

final Set<int> _staffLooks = {
  for (final r in OfficeRole.values) _fnv(staffKey(r)) % (kBodyVariants * kHairVariants * kOutfitVariants),
};

class OfficeCounts {
  const OfficeCounts({
    this.running = 0,
    this.blocked = 0,
    this.waiting = 0,
    this.done = 0,
    this.total = 0,
  });
  final int running, blocked, waiting, done, total;

  ({int done, int total}) get progress => (done: done, total: total);
}

const String idleText = '쉬는 중';

/// 지금 방향: 살아 있고 대기 중이 아니고 글이 비어 있지 않은 첫 방향. 없으면 null.
Map<String, dynamic>? currentDirection(List<Map<String, dynamic>> directions) {
  for (final d in directions) {
    if (d['alive'] != 'dead' &&
        d['waiting'] == null &&
        directionHeadline((d['text'] ?? '').toString()) != null) {
      return d;
    }
  }
  return null;
}

/// 지금 방향의 글. 없으면 null.
String? currentDirectionTitle(List<Map<String, dynamic>> directions) {
  final d = currentDirection(directions);
  return d == null ? null : directionHeadline(d['text'].toString());
}

final RegExp _headMark = RegExp(r'^\s*([#>*\-]+|\d+[.)]|[가-힣][.)])\s*');

/// 여러 줄 방향 글에서 제목 한 줄: 머리표를 떼고 비지 않은 첫 줄. 없으면 null.
String? directionHeadline(String text) {
  for (final line in text.split('\n')) {
    final t = line.replaceFirst(_headMark, '').replaceAll(RegExp(r'\s+'), ' ').trim();
    if (t.isNotEmpty) return t;
  }
  return null;
}

class BlockedIssue {
  const BlockedIssue({this.number, required this.title, required this.sessionKey, this.job});
  final int? number;
  final String? job;
  final String title;
  final String sessionKey;
}

/// 이슈 줄이 지금 실행의 것인지. 다른 실행(elsewhere)이거나 이번 실행 시작 전에 끝났으면 아니다.
bool _inCurrentRun(Map<String, dynamic> run, Map<String, dynamic> e) {
  if (e['elsewhere'] == true) return false;
  final ended = DateTime.tryParse((e['ended_at'] ?? '').toString());
  final started = DateTime.tryParse((run['started_at'] ?? '').toString());
  if (ended == null || started == null) return true;
  return !ended.isBefore(started);
}

String? _stepOf(Map<String, dynamic> e) {
  final cur = e['current'];
  String? step = cur is Map ? cur['step'] as String? : null;
  if (step == null) {
    final ds = e['done_steps'];
    if (ds is List && ds.isNotEmpty) step = ds.last?.toString();
  }
  return step;
}

/// 일을 마치고 사무실에 남아 쉬는 사람(11/11). 일할 때의 역할을 둔다(이름표 · 겉모습이 같게).
class IdleSeat {
  const IdleSeat(this.role, this.seat);
  final OfficeRole role;
  final Seat seat;
}

/// 역할마다 늘 있는 직원의 세션 키(11/11 상주 직원). 겉모습이 이 키에서 나오므로 앱을 다시 열어도 같은 사람이다.
String staffKey(OfficeRole r) => 'staff:${r.name}';

class OfficeSnapshot {
  const OfficeSnapshot(
    this.seats,
    this.counts, {
    this.blockedIssues = const [],
    this.roleActivity = _idleActivity,
    this.roleLead = const {},
    this.idle = const [],
    this.offDuty = 0,
  });
  final Map<OfficeRole, List<Seat>> seats;

  /// 일이 없는 역할의 직원(키 [staffKey]). 역할 순서. 그 역할이 지금 실행에서 마지막으로 맡은 이슈를 seat 에 담는다(없으면 번호 null).
  /// 숫자(counts)에는 세지 않는다.
  final List<IdleSeat> idle;

  /// 화면 밖에서 쉬는 사람 수. 직원은 늘 일곱이라 0 이다(지원 인원 넘침은 연출 상태가 센다).
  final int offDuty;
  final OfficeCounts counts;
  final List<BlockedIssue> blockedIssues;
  final Map<OfficeRole, String> roleActivity;

  /// 역할별 «지금 하는 일» 로 고른 이슈의 번호(없으면 키가 없거나 null).
  final Map<OfficeRole, int?> roleLead;

  /// 역할마다 직원이 지금 맡은 이슈의 작업 id. 다음 명단을 만들 때 [OfficeSnapshot.from] 의 previousStaff 로 넘긴다.
  Map<OfficeRole, String> get staffJobs => {
        for (final e in seats.entries)
          if (e.value.isNotEmpty && e.value.first.sessionKey == staffKey(e.key) && e.value.first.job != null)
            e.key: e.value.first.job!,
      };

  ({int done, int total}) get progress => counts.progress;

  static const Map<OfficeRole, String> _idleActivity = {
    OfficeRole.chief: idleText,
    OfficeRole.designer: idleText,
    OfficeRole.acceptance: idleText,
    OfficeRole.worker: idleText,
    OfficeRole.reviewer: idleText,
    OfficeRole.qa: idleText,
    OfficeRole.arbiter: idleText,
  };

  static Map<OfficeRole, List<Seat>> _empty() =>
      {for (final r in OfficeRole.values) r: <Seat>[]};

  /// [previousStaff] 는 앞 명단의 [staffJobs]. 직원이 맡던 이슈가 그 역할에 남아 있으면 계속 맡게 한다(최종 검토 I2).
  factory OfficeSnapshot.from(
    Map<String, dynamic>? run,
    List<Map<String, dynamic>> directions, {
    Map<OfficeRole, String> previousStaff = const {},
  }) {
    final seats = _empty();
    if (run == null) return _withStaff(seats, const OfficeCounts(), const [], directions, previousStaff: previousStaff);
    final issues = (run['issues'] as List? ?? const [])
        .whereType<Map>()
        .map((e) => Map<String, dynamic>.from(e))
        .where((e) => _inCurrentRun(run, e))
        .toList();
    int count(bool Function(Map<String, dynamic>) f) => issues.where(f).length;
    final alive = run['alive'] == true;
    final counts = OfficeCounts(
      running: !alive
          ? 0
          : count((e) =>
              e['state'] == 'running' ||
              (e['state'] == 'queued' && e['job'] != null)),
      blocked: !alive ? 0 : count((e) => e['state'] == 'blocked'),
      waiting: count((e) => e['state'] == 'waiting'),
      done: count((e) => e['state'] == 'done'),
      total: issues.length,
    );
    if (!alive) return _withStaff(seats, counts, issues, directions, previousStaff: previousStaff);

    int num0(Map<String, dynamic> e) => (e['number'] as int?) ?? 1 << 30;
    final blockedIssues = [
      for (final e in issues.where((e) => e['state'] == 'blocked').toList()
        ..sort((a, b) => num0(a).compareTo(num0(b))))
        BlockedIssue(
          number: e['number'] as int?,
          job: e['job'] as String?,
          title: (e['title'] ?? '').toString(),
          sessionKey: _sessionKeyOf(e, _stepOf(e)),
        ),
    ];
    final byRole = <OfficeRole, List<Map<String, dynamic>>>{};
    for (final e in issues.where((e) => e['state'] == 'running')) {
      byRole.putIfAbsent(roleOfStep(_stepOf(e)), () => []).add(e);
    }
    final activity = <OfficeRole, String>{
      for (final r in OfficeRole.values) r: idleText,
    };
    final lead = <OfficeRole, int?>{};
    byRole.forEach((r, list) {
      list.sort((a, b) => num0(a).compareTo(num0(b)));
      final f = list.first;
      final n = f['number'];
      lead[r] = n is int ? n : null;
      final head = '${n == null ? '' : '#$n '}${f['title'] ?? ''}'.trim();
      activity[r] = list.length > 1 ? '$head 외 ${list.length - 1}건' : head;
    });
    final dirTitle = currentDirectionTitle(directions);
    if (dirTitle != null) activity[OfficeRole.chief] = dirTitle;


    for (final e in issues) {
      final state = e['state'];
      if (state != 'running' && state != 'blocked' && state != 'waiting') {
        continue;
      }
      final step = _stepOf(e);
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
        sessionKey: _sessionKeyOf(e, step),
        sessionId: _rawSessionId(e),
        observedAt: _observedAtOf(e),
      ));
    }
    return _withStaff(seats, counts, issues, directions,
        blockedIssues: blockedIssues, roleActivity: activity, roleLead: lead, previousStaff: previousStaff);
  }

  /// 역할마다 한 사람을 그 역할 직원([staffKey])으로 하고, 일이 없는 역할의 직원은 쉬는 사람으로 둔다(11/11).
  /// 직원은 앞 명단에서 맡던 이슈가 그 역할에 남아 있으면 그것을 계속 맡는다. 아니면 도는 이슈를 먼저, 같으면 번호가 작은 것을 맡는다.
  /// 같은 역할의 나머지는 지원 인원(지금 키 그대로)이다. 총괄은 방향 하나가 계획 · 점검 중이거나 결정을 기다리면 일한다.
  static OfficeSnapshot _withStaff(
    Map<OfficeRole, List<Seat>> seats,
    OfficeCounts counts,
    List<Map<String, dynamic>> issues,
    List<Map<String, dynamic>> directions, {
    List<BlockedIssue> blockedIssues = const [],
    Map<OfficeRole, String> roleActivity = _idleActivity,
    Map<OfficeRole, int?> roleLead = const {},
    Map<OfficeRole, String> previousStaff = const {},
  }) {
    // 멈춤 · 실패 · 끝남 방향은 결정할 일이 아니다(호스트는 멈출 때 wait 를 지우지 않는다, 최종 검토 C1)
    const over = {'stopped', 'failed', 'done'};
    final chief = directions.where((d) => d['alive'] != 'dead' || (d['waiting'] != null && !over.contains(d['status']))).firstOrNull;
    if (chief != null) {
      // 총괄 이름은 번호가 없어 둘이면 구별할 수 없다. 한 명만 앉힌다
      seats[OfficeRole.chief]!.add(Seat(
        title: (chief['text'] ?? '').toString(),
        status: SeatStatus.working,
        sessionKey: 'direction:${chief['id']}',
      ));
    }
    int num0(Seat s) => s.number ?? 1 << 30;
    int busy(Seat s) => switch (s.status) {
          SeatStatus.working || SeatStatus.limitWait || SeatStatus.integrating => 0,
          SeatStatus.blocked => 1,
          _ => 2,
        };
    for (final r in OfficeRole.values) {
      final list = seats[r]!;
      if (list.isEmpty) continue;
      list.sort((a, b) => num0(a).compareTo(num0(b)));
      final prev = previousStaff[r];
      var pick = prev == null ? -1 : list.indexWhere((s) => s.job == prev);
      if (pick < 0) {
        pick = 0;
        for (var i = 1; i < list.length; i++) {
          if (busy(list[i]) < busy(list[pick])) pick = i;
        }
      }
      final f = list.removeAt(pick);
      list.insert(
        0,
        Seat(
          job: f.job,
          number: f.number,
          title: f.title,
          status: f.status,
          now: f.now,
          sessionKey: staffKey(r),
          sessionId: f.sessionId,
          observedAt: f.observedAt,
        ),
      );
    }
    final last = _lastIssueByRole(issues);
    final idle = [
      for (final r in OfficeRole.values)
        if (seats[r]!.isEmpty)
          IdleSeat(
            r,
            Seat(
              job: last[r]?.issue['job'] as String?,
              number: last[r]?.issue['number'] as int?,
              title: (last[r]?.issue['title'] ?? '').toString(),
              status: SeatStatus.idle,
              sessionKey: staffKey(r),
              observedAt: last[r]?.at,
            ),
          ),
    ];
    return OfficeSnapshot(seats, counts,
        blockedIssues: blockedIssues, roleActivity: roleActivity, roleLead: roleLead, idle: idle);
  }

  /// 역할마다 그 단계를 거친 이슈 중 그 역할이 가장 늦게 마친 것과 마친 시각(최종 검토 I3).
  /// 단계마다 끝난 시각은 기록에 없다. 그래서 마지막으로 마친 단계의 역할만 시각을 안다:
  /// 이슈가 끝났으면 ended_at, 아직 돌면 지금 단계가 시작된 때. 그 밖의 역할은 시각 없이 번호로 줄 세운다.
  static Map<OfficeRole, ({Map<String, dynamic> issue, String? at})> _lastIssueByRole(List<Map<String, dynamic>> issues) {
    String order(({Map<String, dynamic> issue, String? at}) c) =>
        '${c.at ?? ''}#${((c.issue['number'] as int?) ?? 0).toString().padLeft(9, '0')}';
    final out = <OfficeRole, ({Map<String, dynamic> issue, String? at})>{};
    for (final e in issues) {
      final done = [...((e['done_steps'] as List?) ?? const []).map((x) => x.toString())];
      final step = _stepOf(e);
      final cur = e['current'];
      final finishedAt = (e['ended_at'] ?? (cur is Map ? (cur['at'] ?? cur['started_at']) : null))?.toString();
      final lastDone = done.isEmpty ? null : roleOfStep(done.last);
      for (final r in {for (final st in [...done, ?step]) roleOfStep(st)}) {
        final now = cur is Map ? cur['step'] as String? : null; // 지금 하는 단계(끝난 이슈는 없음)
        final still = now != null && roleOfStep(now) == r;
        final c = (issue: e, at: !still && r == lastDone ? finishedAt : null);
        final had = out[r];
        if (had == null || order(c).compareTo(order(had)) > 0) out[r] = c;
      }
    }
    return out;
  }

}
