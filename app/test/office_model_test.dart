import 'package:flutter_test/flutter_test.dart';

import 'package:agent_desktop/state/office_model.dart';

Map<String, dynamic> issue(int n, String state,
        {String? step, String now = '', bool elsewhere = false}) =>
    {
      'number': n,
      'job': state == 'done' ? null : 'j$n',
      'title': '이슈 $n',
      'state': state,
      'now': now,
      'current': step == null ? null : {'step': step},
      'done_steps': [],
      'elsewhere': elsewhere,
    };

void main() {
  group('상주 직원(11/11)', idleTests);
  test('일곱 직원의 겉모습은 서로 다르다', () {
    expect({for (final r in OfficeRole.values) appearanceOf(staffKey(r))}, hasLength(7));
  });
  test('지원 인원의 겉모습은 어느 직원과도 같지 않다(설계 §4)', () {
    final staff = {for (final r in OfficeRole.values) appearanceOf(staffKey(r))};
    for (var n = 1; n <= 400; n++) {
      for (final step in ['design', 'acceptance', 'implement', 'test', 'review', 'look', 'qa', 'judge', 'work']) {
        expect(staff, isNot(contains(appearanceOf('job-$n:$step'))), reason: 'job-$n:$step');
      }
    }
  });
  final run = {
    'alive': true,
    'issues': [
      issue(1, 'running', step: 'review'),
      issue(2, 'blocked'),
      issue(3, 'done'),
      issue(4, 'done'),
      issue(5, 'waiting', elsewhere: true),
      issue(6, 'waiting', elsewhere: true),
      issue(7, 'waiting', elsewhere: true),
    ],
  };

  test('글이 빈 방향은 건너뛰고 다음 방향을 총괄 활동으로 쓴다', () {
    final dirs = [
      {'id': 'a', 'alive': 'alive', 'text': ''},
      {'id': 'b', 'alive': 'alive', 'text': '가'},
    ];
    final s = OfficeSnapshot.from({'alive': true, 'issues': []}, dirs);
    expect(s.roleActivity[OfficeRole.chief], '가');
    expect(s.roleActivity[OfficeRole.chief], isNot(idleText));
    expect(currentDirectionTitle(dirs), '가');
  });

  test('살아 있는 방향이 없으면 쉬는 중이고 제목은 null', () {
    final dirs = [
      {'id': 'a', 'alive': 'dead', 'text': '가'},
    ];
    for (final d in [dirs, <Map<String, dynamic>>[]]) {
      final s = OfficeSnapshot.from({'alive': true, 'issues': []}, d);
      expect(s.roleActivity[OfficeRole.chief], idleText);
      expect(currentDirectionTitle(d), isNull);
    }
  });

  test('지금 실행 줄만 센다', () {
    final c = OfficeSnapshot.from(run, []).counts;
    expect(c.running, 1);
    expect(c.blocked, 1);
    expect(c.waiting, 0);
    expect(c.done, 2);
    expect(c.total, 4);
  });

  test('리뷰와 통합 중 자리', () {
    final s = OfficeSnapshot.from({
      'alive': true,
      'issues': [
        issue(1, 'running', step: 'review'),
        issue(2, 'running', step: 'integrate'),
      ],
    }, []);
    expect(s.seats[OfficeRole.reviewer]!.single.status, SeatStatus.working);
    expect(s.seats[OfficeRole.worker]!.single.status, SeatStatus.integrating);
    expect(SeatStatus.integrating.label, '통합 중');
  });

  test('한도 대기', () {
    final s = OfficeSnapshot.from({
      'alive': true,
      'issues': [issue(1, 'running', now: limitWaitText)],
    }, []);
    expect(s.seats[OfficeRole.worker]!.single.status, SeatStatus.limitWait);
  });

  test('alive false 면 이슈 자리는 비고, 살아 있는 방향의 총괄만 일한다(11/11 상주 직원)', () {
    final s = OfficeSnapshot.from({...run, 'alive': false}, [
      {'alive': 'running', 'waiting': null, 'text': 'x'}
    ]);
    for (final r in OfficeRole.values.where((r) => r != OfficeRole.chief)) {
      expect(s.seats[r], isEmpty);
    }
    expect(s.seats[OfficeRole.chief]!.single.sessionKey, staffKey(OfficeRole.chief));
  });

  test('결정을 기다리는 방향이면 총괄이 책상에 앉아 있다(11/11 상주 직원 설계 5)', () {
    final s = OfficeSnapshot.from(null, [
      {'id': 'd1', 'alive': 'dead', 'waiting': 'switch', 'text': 'x'}
    ]);
    expect(s.seats[OfficeRole.chief], hasLength(1));
  });

  test('run 이 null 이면 모두 0', () {
    final c = OfficeSnapshot.from(null, []).counts;
    expect([c.running, c.blocked, c.waiting, c.done, c.total], [0, 0, 0, 0, 0]);
  });

  test('총괄 자리', () {
    final s = OfficeSnapshot.from(run, [
      {'alive': 'running', 'waiting': null, 'text': '가'},
      {'alive': 'running', 'waiting': 'approval', 'text': '나'},
    ]);
    // 11/11 상주 직원: 총괄 이름은 번호가 없어 둘이면 구별되지 않는다. 첫 방향 하나만 총괄이 맡는다(최종 검토 C1)
    expect(s.seats[OfficeRole.chief]!.map((e) => e.title), ['가']);
    expect(s.seats[OfficeRole.chief]!.first.sessionKey, staffKey(OfficeRole.chief));
  });

  test('directionHeadline: 머리표를 떼고 비지 않은 첫 줄', () {
    expect(directionHeadline('가. 사무실 화면 옮기기\n- 세부'), '사무실 화면 옮기기', reason: '가. 머리표');
    expect(directionHeadline('\n  \n# 제목  하나\n둘'), '제목 하나', reason: '빈 줄 건너뜀');
    expect(directionHeadline('가'), '가', reason: '머리표 뒤 글이 없는 한 글자는 그대로');
    expect(directionHeadline('- \n> \n1.'), isNull, reason: '머리표만 있으면 null');
    expect(directionHeadline(''), isNull, reason: '빈 글');
  });
}

/// 쉬는 사람 명단(11/11 사무실 움직임 2단계 1)
Map<String, dynamic> doneIssue(int n, {String state = 'done', String ended = '2026-11-11T10:00:00', String last = 'implement'}) => {
      'number': n,
      'job': 'j$n',
      'title': '이슈 $n',
      'state': state,
      'now': '',
      'current': null,
      'done_steps': ['design', last],
      'ended_at': ended,
      'elsewhere': false,
    };

void idleTests() {
  final base = {'alive': true, 'started_at': '2026-11-11T09:00:00'};
  Map<String, dynamic> at(int n, String step, {String state = 'running'}) =>
      {'number': n, 'job': 'j$n', 'title': '이슈 $n', 'state': state, 'now': '', 'current': {'step': step}, 'done_steps': [], 'elsewhere': false};

  test('실행이 없으면 일곱 직원이 모두 쉰다', () {
    final s = OfficeSnapshot.from(null, const []);
    expect(s.idle.map((e) => e.role).toList(), OfficeRole.values);
    expect(s.idle.map((e) => e.seat.sessionKey).toSet(), {for (final r in OfficeRole.values) staffKey(r)});
    expect(s.idle.every((e) => e.seat.status == SeatStatus.idle), isTrue);
    expect(s.offDuty, 0);
  });

  test('일하는 역할의 직원은 쉬지 않는다', () {
    final s = OfficeSnapshot.from({...base, 'issues': [at(1, 'design')]}, const []);
    expect(s.seats[OfficeRole.designer]!.single.sessionKey, staffKey(OfficeRole.designer));
    expect(s.seats[OfficeRole.designer]!.single.number, 1);
    expect(s.idle.map((e) => e.role), isNot(contains(OfficeRole.designer)));
    expect(s.idle, hasLength(6));
  });

  test('같은 역할 이슈가 여럿이면 첫 이슈만 직원이 맡는다', () {
    final s = OfficeSnapshot.from({...base, 'issues': [at(5, 'implement'), at(3, 'implement'), at(9, 'implement')]}, const []);
    final w = s.seats[OfficeRole.worker]!;
    expect(w.map((e) => e.number).toList(), [3, 5, 9]);
    expect(w.first.sessionKey, staffKey(OfficeRole.worker));
    expect(w.skip(1).map((e) => e.sessionKey).toList(), ['j5:implement', 'j9:implement'], reason: '지원 인원은 직원과 다른 사람');
  });

  test('단계가 바뀌면 앞 역할 직원은 쉬고 다음 직원이 일한다', () {
    final a = OfficeSnapshot.from({...base, 'issues': [at(1, 'design')]}, const []);
    final b = OfficeSnapshot.from({...base, 'issues': [at(1, 'acceptance')]}, const []);
    expect(a.seats[OfficeRole.designer], isNotEmpty);
    expect(b.seats[OfficeRole.designer], isEmpty);
    expect(b.idle.map((e) => e.role), contains(OfficeRole.designer));
    expect(b.seats[OfficeRole.acceptance]!.single.sessionKey, staffKey(OfficeRole.acceptance));
  });

  test('총괄은 방향이 살아 있으면 일한다', () {
    final s = OfficeSnapshot.from(null, const [{'id': 'd1', 'alive': 'alive', 'text': '방향'}]);
    expect(s.seats[OfficeRole.chief]!.single.sessionKey, staffKey(OfficeRole.chief));
    expect(s.idle.map((e) => e.role), isNot(contains(OfficeRole.chief)));
  });

  test('쉬는 직원은 마지막으로 맡은 이슈를 안다', () {
    final issues = [
      {...at(68, 'review', state: 'done'), 'current': null, 'done_steps': ['design', 'implement', 'review'], 'ended_at': '2026-11-11T10:00:00'},
      {...at(69, 'review', state: 'done'), 'current': null, 'done_steps': ['design', 'implement'], 'ended_at': '2026-11-11T11:00:00'},
    ];
    final s = OfficeSnapshot.from({...base, 'alive': false, 'issues': issues}, const []);
    final reviewer = s.idle.firstWhere((e) => e.role == OfficeRole.reviewer).seat;
    expect(reviewer.number, 68);
    expect(reviewer.job, 'j68');
    expect(reviewer.observedAt, '2026-11-11T10:00:00');
    expect(s.idle.firstWhere((e) => e.role == OfficeRole.designer).seat.number, 69, reason: '더 늦게 끝난 이슈');
    expect(s.idle.firstWhere((e) => e.role == OfficeRole.arbiter).seat.number, isNull);
  });

  test('멈춘 방향은 결정을 기다리던 채여도 총괄을 책상에 두지 않는다(최종 검토 C1)', () {
    final s = OfficeSnapshot.from(null, const [
      {'id': 'd1', 'alive': 'dead', 'waiting': 'approval', 'status': 'stopped'},
      {'id': 'd2', 'alive': 'dead', 'waiting': 'failed', 'status': 'failed'},
    ]);
    expect(s.seats[OfficeRole.chief], isEmpty);
    expect(s.idle.map((e) => e.role), contains(OfficeRole.chief));
  });

  test('살아 있는 방향이 둘이어도 총괄은 한 명이다(최종 검토 C1)', () {
    final s = OfficeSnapshot.from(null, const [
      {'id': 'd1', 'alive': 'alive', 'text': '가'},
      {'id': 'd2', 'alive': 'dead', 'waiting': 'approval', 'status': 'waiting', 'text': '나'},
    ]);
    expect(s.seats[OfficeRole.chief]!.map((e) => e.sessionKey).toList(), [staffKey(OfficeRole.chief)]);
  });

  test('확인 대기 이슈보다 도는 이슈를 직원이 맡는다(최종 검토 I1)', () {
    final s = OfficeSnapshot.from({...base, 'issues': [at(60, 'implement', state: 'waiting'), at(69, 'implement')]}, const []);
    final w = s.seats[OfficeRole.worker]!;
    expect(w.first.sessionKey, staffKey(OfficeRole.worker));
    expect(w.first.number, 69);
    expect(s.roleLead[OfficeRole.worker], 69, reason: '상황판과 같은 이슈');
  });

  test('직원은 맡던 이슈가 그 역할에 남아 있으면 계속 맡는다(최종 검토 I2)', () {
    final s1 = OfficeSnapshot.from({...base, 'issues': [at(69, 'implement')]}, const []);
    expect(s1.staffJobs[OfficeRole.worker], 'j69');
    final s2 = OfficeSnapshot.from({...base, 'issues': [at(68, 'implement'), at(69, 'implement')]}, const [], previousStaff: s1.staffJobs);
    final w = s2.seats[OfficeRole.worker]!;
    expect(w.first.sessionKey, staffKey(OfficeRole.worker));
    expect(w.first.number, 69, reason: '먼저 맡은 #69 를 계속 맡고, 나중에 온 #68 은 지원 인원');
    expect(w[1].number, 68);
  });

  test('쉬는 직원의 마지막 이슈와 시각은 그 역할이 단계를 마친 때로 정한다(최종 검토 I3)', () {
    final issues = [
      {...at(68, 'review', state: 'done'), 'current': null, 'done_steps': ['design', 'acceptance', 'implement', 'review', 'integrate'], 'ended_at': '2026-11-11T10:00:00'},
      {...at(70, 'acceptance'), 'current': {'step': 'acceptance', 'at': '2026-11-11T11:00:00'}, 'done_steps': ['design']},
    ];
    final s = OfficeSnapshot.from({...base, 'issues': issues}, const []);
    final designer = s.idle.firstWhere((e) => e.role == OfficeRole.designer).seat;
    expect(designer.number, 70, reason: '설계를 가장 늦게 마친 이슈');
    expect(designer.observedAt, '2026-11-11T11:00:00', reason: '설계를 마친 때 = 다음 단계가 시작된 때');
    final reviewer = s.idle.firstWhere((e) => e.role == OfficeRole.reviewer).seat;
    expect(reviewer.number, 68);
    expect(reviewer.observedAt, isNull, reason: '리뷰를 마친 시각은 기록에 없다(이슈가 끝난 시각이 아니다)');
  });

  test('숫자는 그대로다', () {
    final s = OfficeSnapshot.from({...base, 'issues': [at(1, 'design'), at(2, 'implement'), {...at(3, 'review', state: 'done')}]}, const []);
    expect(s.counts.running, 2);
    expect(s.counts.done, 1);
  });
}
