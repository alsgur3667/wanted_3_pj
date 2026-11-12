import 'package:flutter_test/flutter_test.dart';
import 'package:agent_desktop/api/host_client.dart';
import 'package:agent_desktop/state/automation_controller.dart';
import 'package:agent_desktop/state/office_controller.dart';
import 'package:agent_desktop/state/office_model.dart';

Map<String, dynamic> _run({bool alive = true}) {
  const old = '2026-11-07T09:00:00';
  const now = '2026-11-08T11:00:00';
  Map<String, dynamic> i(int n, String state,
          {bool elsewhere = false, String? ended, String? step}) =>
      {
        'number': n,
        'job': 'job-$n',
        'title': '제목$n',
        'state': state,
        'elsewhere': elsewhere,
        'ended_at': ended,
        if (step != null) 'current': {'step': step},
      };
  return {
    'id': 'r1',
    'alive': alive,
    'started_at': '2026-11-08T10:00:00',
    'issues': [
      for (var n = 1; n <= 3; n++) i(n, 'waiting', ended: old),
      for (var n = 4; n <= 8; n++) i(n, 'done', ended: old),
      i(9, 'blocked', elsewhere: true),
      i(10, 'blocked', elsewhere: true),
      i(11, 'running', step: 'design'),
      i(12, 'running', step: 'review'),
      i(13, 'blocked', step: 'implement'),
      i(14, 'waiting', ended: now),
      i(15, 'done', ended: now),
    ],
  };
}

void main() {
  test('지금 실행 것만 센다', () {
    final s = OfficeSnapshot.from(_run(), const []);
    expect(s.counts.running, 2);
    expect(s.counts.blocked, 1);
    expect(s.counts.waiting, 1);
    expect(s.progress, (done: 1, total: 5));
    expect(s.blockedIssues.length, 1);
    expect(s.blockedIssues.first.number, 13);
    expect(s.blockedIssues.first.title, '제목13');
    expect(s.blockedIssues.first.sessionKey, 'job-13:implement');
  });

  test('실행이 죽었으면 진행 · 막힘 0', () {
    final s = OfficeSnapshot.from(_run(alive: false), const []);
    expect(s.counts.running, 0);
    expect(s.counts.blocked, 0);
    expect(s.blockedIssues, isEmpty);
    expect(s.roleActivity.values.every((v) => v == idleText), isTrue);
  });

  test('역할마다 한 줄', () {
    final a = OfficeSnapshot.from(_run(), const []).roleActivity;
    expect(a.keys.toSet(), OfficeRole.values.toSet());
    expect(a[OfficeRole.designer], '#11 제목11');
    expect(a[OfficeRole.reviewer], '#12 제목12');
    for (final r in [
      OfficeRole.chief,
      OfficeRole.acceptance,
      OfficeRole.worker,
      OfficeRole.qa,
      OfficeRole.arbiter,
    ]) {
      expect(a[r], '쉬는 중');
    }
  });

  test('컨트롤러도 같은 값을 낸다', () {
    final auto = AutomationController(HostClient());
    auto.run = _run();
    final c = OfficeController(auto);
    expect(c.counts.running, 2);
    expect(c.progress, (done: 1, total: 5));
    expect(c.blockedIssues.length, 1);
    expect(c.roleActivity[OfficeRole.designer], '#11 제목11');
  });
}
