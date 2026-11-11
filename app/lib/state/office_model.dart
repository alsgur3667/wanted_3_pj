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
int appearanceOf(String sessionKey) {
  var h = 0x811C9DC5;
  for (final b in utf8.encode(sessionKey)) {
    h = ((h ^ b) * 0x01000193) & 0xFFFFFFFF;
  }
  return h % (kBodyVariants * kHairVariants * kOutfitVariants);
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

/// 사무실에 남아 돌아다니는 쉬는 사람 수의 상한(원본 office.js:14 MAX_WANDERERS).
const maxWanderers = 7;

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

  /// 지금 실행(끝났으면 마지막 실행)에서 끝난 이슈(합침 · 건너뜀)의 작업자. 최근에 끝난 순, 최대 [maxWanderers].
  /// 숫자(counts)에는 세지 않는다. 포기한 작업은 «확인 대기» 로 책상에 남는다.
  final List<IdleSeat> idle;

  /// [maxWanderers] 를 넘어 화면 밖에서 쉬는 사람 수.
  final int offDuty;
  final OfficeCounts counts;
  final List<BlockedIssue> blockedIssues;
  final Map<OfficeRole, String> roleActivity;

  /// 역할별 «지금 하는 일» 로 고른 이슈의 번호(없으면 키가 없거나 null).
  final Map<OfficeRole, int?> roleLead;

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

  factory OfficeSnapshot.from(
    Map<String, dynamic>? run,
    List<Map<String, dynamic>> directions,
  ) {
    final seats = _empty();
    if (run == null) return OfficeSnapshot(seats, const OfficeCounts());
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
    final (idle, offDuty) = _idleOf(issues);
    if (!alive) return OfficeSnapshot(seats, counts, idle: idle, offDuty: offDuty);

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
    for (final d in directions) {
      if (d['alive'] != 'dead' && d['waiting'] == null) {
        seats[OfficeRole.chief]!.add(Seat(
          title: (d['text'] ?? '').toString(),
          status: SeatStatus.working,
          sessionKey: 'direction:${d['id']}',
        ));
      }
    }
    return OfficeSnapshot(seats, counts,
        blockedIssues: blockedIssues, roleActivity: activity, roleLead: lead, idle: idle, offDuty: offDuty);
  }

  static (List<IdleSeat>, int) _idleOf(List<Map<String, dynamic>> issues) {
    final done = issues.where((e) => e['state'] == 'done' || e['state'] == 'skipped').toList()
      ..sort((a, b) {
        final c = (b['ended_at'] ?? '').toString().compareTo((a['ended_at'] ?? '').toString());
        return c != 0 ? c : ((b['number'] as int?) ?? 0).compareTo((a['number'] as int?) ?? 0);
      });
    final shown = [
      for (final e in done.take(maxWanderers))
        () {
          final steps = (e['done_steps'] as List?) ?? const [];
          final step = _stepOf(e) ?? (steps.isEmpty ? null : steps.last.toString());
          return IdleSeat(
            roleOfStep(step),
            Seat(
              job: e['job'] as String?,
              number: e['number'] as int?,
              title: (e['title'] ?? '').toString(),
              status: SeatStatus.idle,
              sessionKey: _sessionKeyOf(e, step),
              observedAt: (e['ended_at'] ?? '').toString(),
            ),
          );
        }(),
    ];
    return (shown, done.length - shown.length);
  }
}
