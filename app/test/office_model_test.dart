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
  group('쉬는 사람(11/11)', idleTests);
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

  test('alive false 면 자리가 비는다', () {
    final s = OfficeSnapshot.from({...run, 'alive': false}, [
      {'alive': 'running', 'waiting': null, 'text': 'x'}
    ]);
    for (final r in OfficeRole.values) {
      expect(s.seats[r], isEmpty);
    }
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
    expect(s.seats[OfficeRole.chief]!.map((e) => e.title), ['가']);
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

  test('끝난 이슈는 쉬는 사람이 된다', () {
    final s = OfficeSnapshot.from({...base, 'issues': [issue(1, 'running', step: 'review'), doneIssue(3), doneIssue(4, state: 'skipped')]}, const []);
    expect(s.idle.map((e) => e.seat.number).toSet(), {3, 4});
    expect(s.idle.every((e) => e.seat.status == SeatStatus.idle), isTrue);
    expect(s.idle.firstWhere((e) => e.seat.number == 3).seat.sessionKey, 'j3:implement', reason: '일할 때와 같은 사람');
    expect(s.idle.firstWhere((e) => e.seat.number == 3).role, roleOfStep('implement'));
  });

  test('포기한 작업은 쉬는 사람이 아니다', () {
    final s = OfficeSnapshot.from({...base, 'issues': [issue(5, 'waiting')]}, const []);
    expect(s.idle, isEmpty);
  });

  test('쉬는 사람은 최근 끝난 7명까지, 나머지는 화면 밖', () {
    final issues = [for (var i = 0; i < 9; i++) doneIssue(10 + i, ended: '2026-11-11T10:0$i:00')];
    final s = OfficeSnapshot.from({...base, 'issues': issues}, const []);
    expect(s.idle, hasLength(7));
    expect(s.offDuty, 2);
    expect(s.idle.first.seat.number, 18, reason: '가장 최근에 끝난 사람부터');
  });

  test('실행이 끝나도 쉬는 사람은 남는다', () {
    final s = OfficeSnapshot.from({...base, 'alive': false, 'issues': [doneIssue(3)]}, const []);
    expect(s.idle.single.seat.number, 3);
    expect(s.seats.values.every((l) => l.isEmpty), isTrue);
  });

  test('쉬는 사람은 숫자에 세지 않는다', () {
    final a = OfficeSnapshot.from({...base, 'issues': [issue(1, 'running', step: 'review'), doneIssue(3)]}, const []);
    final b = OfficeSnapshot.from({...base, 'issues': [issue(1, 'running', step: 'review'), issue(3, 'done')]}, const []);
    expect(a.counts.running, b.counts.running);
    expect(a.counts.done, b.counts.done);
  });
}
