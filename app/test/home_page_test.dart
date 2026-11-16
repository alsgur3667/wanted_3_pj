import 'package:agent_desktop/host/host_supervisor.dart';
import 'package:agent_desktop/platform/folder_opener.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:agent_desktop/api/host_client.dart';
import 'package:agent_desktop/state/chat_controller.dart';
import 'package:agent_desktop/ui/automation/automation_page.dart';
import 'package:agent_desktop/ui/home_page.dart';
import 'package:agent_desktop/ui/settings_page.dart';
import 'package:agent_desktop/ui/theme.dart';

import 'chat_controller_test.dart' show FakeHost;

/// [demo]: 시연 빌드(DEMO_MODE)처럼 데모 계정 버튼을 보일지. 평소 빌드는 숨긴다(11/09)
Future<ChatController> pump(WidgetTester tester, FakeHost host, {bool demo = true, FakeHost? team}) async {
  tester.view.physicalSize = const Size(1400, 900);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final ctrl = team == null
      ? ChatController(HostClient(client: host.client), pollEvery: null)
      : ChatController(HostClient(baseUrl: 'http://127.0.0.1:8766', client: team.client), local: HostClient(client: host.client), pollEvery: null);
  await tester.pumpWidget(MaterialApp(
    theme: buildTheme(Brightness.light),
    home: HomePage(controller: ctrl, openSettings: (_) async {}, demoAccounts: demo),
  ));
  await tester.pumpAndSettle();
  return ctrl;
}

void main() {
  testWidgets('처음에는 로그인 창과 데모 계정 버튼이 나온다', (tester) async {
    await pump(tester, FakeHost());
    expect(find.text('팀 전담 AI 매니저에 로그인'), findsOneWidget);
    for (final label in ['기획자로 보기', '개발자로 보기', '디자이너로 보기']) {
      expect(find.text(label), findsOneWidget);
    }
  });

  group('평소 빌드 로그인(11/09)', () {
    testWidgets('데모 계정 버튼 없이 로그인 칸과 «로컬로 사용하기»가 보인다', (tester) async {
      await pump(tester, FakeHost(), demo: false);
      expect(find.text('데모 계정으로 보기'), findsNothing);
      expect(find.text('개발자로 보기'), findsNothing);
      expect(find.text('시연용 데모 계정이에요'), findsNothing);
      expect(find.widgetWithText(FilledButton, '로그인'), findsOneWidget);
      expect(find.text('로컬로 사용하기'), findsOneWidget);
    });

    testWidgets('«로컬로 사용하기»를 누르면 로그인 없이 로컬 계정으로 들어간다', (tester) async {
      final ctrl = await pump(tester, FakeHost(), demo: false);
      await tester.tap(find.text('로컬로 사용하기'));
      await tester.pumpAndSettle();
      expect(ctrl.meId, 'local');
      expect(find.text('팀 전담 AI 매니저에 로그인'), findsNothing);
    });

    testWidgets('팀 서버가 꺼져 있으면 로그인을 잠그고 «로컬로 사용하기»를 앞에 둔다', (tester) async {
      final ctrl = await pump(tester, FakeHost(), demo: false, team: FakeHost()..healthy = false);
      expect(find.text('팀 서버에 연결되지 않았어요'), findsOneWidget);
      final login = tester.widget<FilledButton>(find.widgetWithText(FilledButton, '로그인'));
      expect(login.onPressed, isNull);
      expect(find.widgetWithText(FilledButton, '로컬로 사용하기'), findsOneWidget);   // 주 버튼
      await tester.tap(find.text('로컬로 사용하기'));
      await tester.pumpAndSettle();
      expect(ctrl.meId, 'local');
    });

    testWidgets('팀 서버가 켜져 있으면 연결됨을 보이고 «로컬로 사용하기»는 보조 버튼이다', (tester) async {
      await pump(tester, FakeHost(), demo: false, team: FakeHost());
      expect(find.text('팀 서버 연결됨'), findsOneWidget);
      expect(find.widgetWithText(OutlinedButton, '로컬로 사용하기'), findsOneWidget);
    });
  });

  testWidgets('데모 버튼을 누르면 아이디 · 비밀번호가 채워지고 로그인하면 프로젝트가 보인다', (tester) async {
    final ctrl = await pump(tester, FakeHost());
    await tester.tap(find.text('개발자로 보기'));
    await tester.pump();
    expect(find.text('hyunwoo'), findsOneWidget); // 아이디 칸
    await tester.tap(find.widgetWithText(FilledButton, '로그인'));
    await tester.pumpAndSettle();
    expect(ctrl.meId, 'hyunwoo');
    expect(find.text('쇼핑앱'), findsWidgets);
    expect(find.text('사내 예약 시스템'), findsOneWidget);
    expect(find.text('# 개발'), findsOneWidget);
    expect(find.text('팀 채팅'), findsNWidgets(2));
    expect(find.text('+ 채널 추가'), findsNWidgets(2));
    await tester.dragUntilVisible(find.text('(나)'), find.byType(ListView).first, const Offset(0, -200));
    expect(find.text('(나)'), findsOneWidget);
    expect(find.text('지수'), findsWidgets); // 구성원 · 다른 사람이 쓴 글의 이름
  });

  testWidgets('다른 사람이 쓴 글에는 이름이 붙는다', (tester) async {
    final ctrl = await pump(tester, FakeHost());
    await ctrl.chooseAccount('hyunwoo');
    await tester.pumpAndSettle();
    await tester.tap(find.text('# 요청').first);
    await tester.pumpAndSettle();
    expect(find.text('버튼이 안 눌려요'), findsOneWidget);
    expect(find.text('지수'), findsNWidgets(2)); // 구성원 목록 + 글쓴이
  });

  testWidgets('팀 채팅을 누르면 위쪽에 팀 채팅이 보이고 입력칸이 @매니저를 안내한다', (tester) async {
    final ctrl = await pump(tester, FakeHost());
    await ctrl.chooseAccount('jisoo');
    await tester.pumpAndSettle();
    await tester.tap(find.text('팀 채팅').first);
    await tester.pumpAndSettle();
    expect(ctrl.inTeamChat, isTrue);
    expect(find.text('팀 채팅'), findsNWidgets(2)); // 사이드바 + 위쪽 제목
    expect(find.text('팀원에게 메시지 보내기 · @매니저로 매니저 부르기'), findsOneWidget);
  });

  testWidgets('프로젝트 옆 표시를 누르면 내 작업 도구 고르기 창이 열린다', (tester) async {
    final ctrl = await pump(tester, FakeHost());
    await ctrl.chooseAccount('jisoo');
    await tester.pumpAndSettle();
    expect(find.text('Notion 설정 필요'), findsOneWidget);
    await tester.tap(find.text('Notion 설정 필요'));
    await tester.pumpAndSettle();
    expect(find.text('내 작업 도구 · 쇼핑앱'), findsOneWidget);
    for (final name in ['GitHub', 'Jira', 'Notion', 'Confluence', 'Slack']) {
      expect(find.text(name), findsWidgets);
    }
    await tester.tap(find.text('Slack'));
    await tester.pumpAndSettle();
    await tester.enterText(find.descendant(of: find.byType(AlertDialog), matching: find.byType(TextField)), 'C123');
    await tester.tap(find.text('저장'));
    await tester.pumpAndSettle();
    expect(ctrl.myConnection(ctrl.projects.first)['tracker'], 'slack');
    expect(find.text('Slack'), findsWidgets); // 사이드바 표시가 바뀐다
  });

  testWidgets('틀린 비밀번호면 로그인 창에 이유가 보인다', (tester) async {
    final ctrl = await pump(tester, FakeHost());
    await tester.enterText(find.widgetWithText(TextField, '아이디'), 'jisoo');
    await tester.enterText(find.widgetWithText(TextField, '비밀번호'), 'x');
    await tester.tap(find.widgetWithText(FilledButton, '로그인'));
    await tester.pumpAndSettle();
    expect(find.text('아이디나 비밀번호가 틀렸다'), findsOneWidget);
    expect(ctrl.me, isNull);
  });

  testWidgets('설정 화면 맨 위에서 프로젝트마다 저장소(작업 도구)를 연결한다', (tester) async {
    tester.view.physicalSize = const Size(1400, 900);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final host = FakeHost();
    final ctrl = ChatController(HostClient(client: host.client), pollEvery: null);
    await ctrl.checkHost();
    await ctrl.chooseAccount('hyunwoo');
    await tester.pumpWidget(MaterialApp(
      theme: buildTheme(Brightness.light),
      home: SettingsPage(client: ctrl.client, presetId: 'dev', ctrl: ctrl),
    ));
    await tester.pumpAndSettle();
    expect(find.text('팀의 작업 도구'), findsOneWidget);
    expect(find.text('쇼핑앱'), findsOneWidget);
    expect(find.text('사내 예약 시스템'), findsOneWidget);
    expect(find.text('o/r'), findsOneWidget); // 쇼핑앱에서 현우가 고른 GitHub 저장소
    expect(find.text('지수'), findsOneWidget); // 다른 팀원 줄도 보인다
    await tester.tap(find.widgetWithText(OutlinedButton, '바꾸기').first);
    await tester.pumpAndSettle();
    await tester.enterText(find.descendant(of: find.byType(AlertDialog), matching: find.byType(TextField)),
        'alsgur3667/wanted_3_pj');
    await tester.tap(find.widgetWithText(FilledButton, '저장'));
    await tester.pumpAndSettle();
    expect(ctrl.myConnection(ctrl.projects.first)['target'], 'alsgur3667/wanted_3_pj');
    expect(find.text('alsgur3667/wanted_3_pj'), findsOneWidget);
  });

  testWidgets('다크 · 라이트 모드 버튼은 로그인 창과 사이드바에 있다', (tester) async {
    final ctrl = await pump(tester, FakeHost());
    expect(ctrl.theme.value, ThemeMode.system);
    await tester.tap(find.byTooltip('다크 모드로'));
    await tester.pump();
    expect(ctrl.theme.value, ThemeMode.dark);
    await ctrl.chooseAccount('jisoo');
    await tester.pumpAndSettle();
    expect(find.byType(ThemeToggle), findsOneWidget);
  });

  testWidgets('로그인하면 홈: 인사 · 카드 · 최근 대화 · 모델 상태 · 에이전트, 왼쪽 메뉴', (tester) async {
    final ctrl = await pump(tester, FakeHost());
    await ctrl.chooseAccount('hyunwoo');
    await tester.pumpAndSettle();
    expect(find.text('일반 대화'), findsOneWidget);
    expect(find.text('파일 정리 · 검색'), findsNWidgets(2)); // 메뉴 + 홈 카드
    expect(find.text('최근 대화'), findsOneWidget);
    expect(find.text('모델 상태'), findsOneWidget);
    expect(find.text('팀 전담 매니저'), findsOneWidget);
    for (final menu in ['홈', '에이전트', '모델 관리', '설정', '내 대화']) {
      expect(find.text(menu), findsWidgets);
    }
    await tester.tap(find.text('파일 정리 · 검색').last); // 홈 카드
    await tester.pumpAndSettle();
    expect(ctrl.view, Screen.files);
    expect(find.text('다룰 폴더'), findsOneWidget);
    expect(find.text('내용으로 찾기'), findsOneWidget);
    await tester.tap(find.text('매니저와 대화로 정리하기'));
    await tester.pumpAndSettle();
    expect(ctrl.inPersonal, isTrue);
    expect(find.textContaining('다운로드 폴더'), findsOneWidget); // 입력칸 안내
    await tester.tap(find.text('모델 관리'));
    await tester.pumpAndSettle();
    expect(find.textContaining('Whisper 연결 전'), findsOneWidget);
    expect(find.text('서버 감시 도구 연결 전'), findsOneWidget);
  });

  testWidgets('모델 상태 카드의 드롭다운으로 서버 · GPT · 자동을 바꾼다', (tester) async {
    final host = FakeHost();
    final ctrl = await pump(tester, host);
    await ctrl.chooseAccount('hyunwoo');
    await tester.pumpAndSettle();
    expect(find.text('서버 모델'), findsOneWidget);          // 지금 고른 것
    await tester.tap(find.text('서버 모델'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('GPT').last);
    await tester.pumpAndSettle();
    expect(host.modelChoice['choice'], 'gpt');
    expect(find.text('gpt-5.6-luna'), findsWidgets);        // 카드 · 왼쪽 상태 줄의 모델 이름도 바로 바뀐다
    expect(find.text('qwen'), findsNothing);
  });

  testWidgets('CLI가 있으면 CLI 모델 드롭다운이 보이고 고르면 호스트에 저장한다', (tester) async {
    final host = FakeHost()..cliModel = {'available': true, 'alias': 'haiku', 'options': ['haiku', 'sonnet', 'opus']};
    final ctrl = await pump(tester, host);
    await ctrl.chooseAccount('hyunwoo');
    await tester.pumpAndSettle();
    expect(find.text('CLI 모델'), findsOneWidget);
    await tester.tap(find.text('빠르고 작음 (haiku)'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('기본 (sonnet)').last);
    await tester.pumpAndSettle();
    expect(host.cliModel['alias'], 'sonnet');
  });

  testWidgets('CLI가 없으면 CLI 모델 드롭다운이 없다', (tester) async {
    final ctrl = await pump(tester, FakeHost());
    await ctrl.chooseAccount('hyunwoo');
    await tester.pumpAndSettle();
    expect(find.text('CLI 모델'), findsNothing);
  });

  testWidgets('자동에서 CLI가 답했으면 마지막 답에 CLI가 보인다', (tester) async {
    final host = FakeHost()..modelChoice = {
      'choice': 'auto',
      'used': 'cli',
      'options': [
        {'id': 'cli', 'label': '내 Claude CLI', 'model': 'claude-cli/haiku', 'where': '내 PC'},
        {'id': 'auto', 'label': '자동', 'model': null, 'where': null},
      ],
    };
    final ctrl = await pump(tester, host);
    await ctrl.chooseAccount('hyunwoo');
    await tester.pumpAndSettle();
    expect(find.text('마지막 답: CLI'), findsOneWidget);
  });

  testWidgets('호스트를 못 켜면 이유가 띠에 보이고 자세히에서 기록을 본다', (tester) async {
    tester.view.physicalSize = const Size(1400, 900);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final host = FakeHost()..healthy = false;
    final ctrl = ChatController(
      HostClient(client: host.client),
      pollEvery: null,
      supervisor: HostSupervisor(
        'http://127.0.0.1:8765',
        probe: () async => HostProbe.down,
        findHost: () => 'C:/h',
        pythonExists: (_) => true,
        start: (_, __) async {},
        readLog: () async => 'Traceback: 원인',
        delay: () async {},
        attempts: 1,
      ),
    );
    await tester.pumpWidget(MaterialApp(
      theme: buildTheme(Brightness.light),
      home: HomePage(controller: ctrl, openSettings: (_) async {}),
    ));
    await tester.pumpAndSettle();
    expect(find.textContaining('제때 켜지지'), findsOneWidget);
    await tester.tap(find.text('자세히'));
    await tester.pumpAndSettle();
    expect(find.textContaining('Traceback: 원인'), findsOneWidget);
  });

  testWidgets('호스트를 못 켜면 «기록 폴더 열기» 로 기록 폴더를 연다(11/16 공유용 배포본)', (tester) async {
    tester.view.physicalSize = const Size(1400, 900);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final opened = <String>[];
    final before = openFolder;
    openFolder = (path) async => opened.add(path);
    addTearDown(() => openFolder = before);
    final host = FakeHost()..healthy = false;
    final ctrl = ChatController(
      HostClient(client: host.client),
      pollEvery: null,
      supervisor: HostSupervisor(
        'http://127.0.0.1:8765',
        probe: () async => HostProbe.down,
        findHost: () => 'C:/h',
        pythonExists: (_) => true,
        start: (_, __) async {},
        readLog: () async => 'Traceback: 원인',
        delay: () async {},
        attempts: 1,
      ),
    );
    await tester.pumpWidget(MaterialApp(
      theme: buildTheme(Brightness.light),
      home: HomePage(controller: ctrl, openSettings: (_) async {}),
    ));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('host-log-folder')));
    await tester.pumpAndSettle();
    expect(opened, hasLength(1));
    expect(opened.single.replaceAll(r'\', '/'), endsWith('/AgentHost'));
  });

  testWidgets('모델을 바꿀 수 없는 호스트면 드롭다운이 없다', (tester) async {
    final host = FakeHost()..modelChoice = {'choice': null, 'options': [], 'used': null};
    final ctrl = await pump(tester, host);
    await ctrl.chooseAccount('hyunwoo');
    await tester.pumpAndSettle();
    expect(find.text('서버 모델'), findsNothing);
    expect(find.text('모델 상태'), findsOneWidget);
  });

  testWidgets('화면 배율이 큰 창(1280×720)에서도 모델 상태 · GPU · 에이전트가 보인다', (tester) async {
    tester.view.physicalSize = const Size(2560, 1440);
    tester.view.devicePixelRatio = 2;
    addTearDown(tester.view.reset);
    final ctrl = ChatController(HostClient(client: FakeHost().client), pollEvery: null);
    await tester.pumpWidget(MaterialApp(
      theme: buildTheme(Brightness.dark),
      home: HomePage(controller: ctrl, openSettings: (_) async {}),
    ));
    await tester.pumpAndSettle();
    await ctrl.chooseAccount('hyunwoo');
    await tester.pumpAndSettle();
    expect(find.text('모델 상태'), findsOneWidget);
    expect(find.text('서버 GPU'), findsOneWidget);
    expect(find.text('VRAM'), findsOneWidget);
    expect(find.text('회의 서기'), findsOneWidget);
  });

  group('자동화 작업 메뉴', () {
    Future<ChatController> login(WidgetTester tester, Map<String, dynamic>? summary) async {
      final host = FakeHost()..automationSummary = summary;
      final ctrl = await pump(tester, host);
      await ctrl.chooseAccount('hyunwoo');
      await tester.pumpAndSettle();
      await ctrl.automation.refresh();
      await tester.pump();
      return ctrl;
    }

    testWidgets('왼쪽 목록에 «사무실»이 없고, 자동화 작업 안의 탭으로 들어간다(11/10)', (tester) async {
      await login(tester, {'running': 0, 'waiting': 0, 'latest': null});
      expect(find.text('사무실'), findsNothing);
      await tester.tap(find.text('자동화 작업').first);
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 100));
      expect(find.byKey(const Key('tab-office')), findsOneWidget);
    });

    testWidgets('자동화 작업에서 다른 메뉴로 옮겨도 예외가 없다(11/10)', (tester) async {
      // 화면을 닫는 중(트리가 잠긴 때)에 컨트롤러 알림을 보내 단언에 걸리던 결함
      await login(tester, {'running': 0, 'waiting': 0, 'latest': null});
      await tester.tap(find.text('자동화 작업').first);
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 100));
      await tester.tap(find.text('홈').first);
      await tester.pump();
      expect(tester.takeException(), isNull);
    });

    testWidgets('API 가 없으면 메뉴와 카드를 숨긴다', (tester) async {
      await login(tester, null);
      expect(find.text('자동화 작업'), findsNothing);
    });

    testWidgets('기록이 없으면 메뉴만 있고 카드는 없다', (tester) async {
      await login(tester, {'running': 0, 'waiting': 0, 'latest': null});
      expect(find.text('자동화 작업'), findsOneWidget);
      expect(find.byKey(const Key('automation-home-card')), findsNothing);
    });

    testWidgets('자동화 작업 화면에서 메뉴를 다시 누르면 맨 위 화면으로 돌아간다', (tester) async {
      // 11/09: 이슈 상세에서 왼쪽 «자동화 작업»을 눌러도 상세가 그대로 남았다
      final ctrl = await login(tester, {'running': 0, 'waiting': 0, 'latest': null});
      await tester.tap(find.text('자동화 작업'));
      await tester.pump();
      final first = tester.widget<AutomationPage>(find.byType(AutomationPage)).reopened;
      await tester.tap(find.text('자동화 작업').first);
      await tester.pump();
      expect(ctrl.view, Screen.automation);
      expect(tester.widget<AutomationPage>(find.byType(AutomationPage)).reopened, first + 1);
    });

    testWidgets('메뉴가 홈 바로 다음에 있다', (tester) async {
      await login(tester, {'running': 0, 'waiting': 0, 'latest': null});
      final home = tester.getTopLeft(find.text('홈').first).dy;
      final auto = tester.getTopLeft(find.text('자동화 작업')).dy;
      final files = tester.getTopLeft(find.text('파일 정리 · 검색').first).dy;
      expect(home < auto && auto < files, isTrue);
    });

    testWidgets('도는 수와 깜빡임이 보인다', (tester) async {
      await login(tester, {'running': 2, 'waiting': 0, 'latest': 'r1'});
      expect(find.byKey(const Key('automation-running-dot')), findsOneWidget);
      expect(find.text('2'), findsOneWidget);
      expect(find.textContaining('자동화 작업 2개 진행 중'), findsOneWidget);
    });

    testWidgets('끝난 카드는 최근 실행의 합침 포기 건너뜀을 센다', (tester) async {
      await login(tester, {'running': 0, 'waiting': 2, 'latest': 'r1', 'counts': {'merged': 3, 'gave_up': 1, 'blocked': 0, 'skipped': 1}, 'review': true});
      expect(find.textContaining('합침 3 · 포기 1 · 건너뜀 1 · main 으로 보내기 전에 확인해 주세요'), findsOneWidget);
      expect(find.textContaining('확인할 이슈'), findsNothing);
    });

    testWidgets('볼 이슈가 없어도 main 으로 보낼 PR 이 남았으면 확인이 보인다', (tester) async {
      await login(tester, {'running': 0, 'waiting': 0, 'latest': 'r1', 'counts': {'merged': 2, 'gave_up': 0, 'blocked': 0, 'skipped': 0}, 'review': true});
      expect(find.text('확인'), findsOneWidget);
      expect(find.byKey(const Key('automation-home-card')), findsOneWidget);
      expect(find.textContaining('합침 2 · main 으로 보내기 전에 확인해 주세요'), findsOneWidget);
    });

    testWidgets('끝나면 확인이 보이고 카드를 누르면 화면으로 간다', (tester) async {
      final ctrl = await login(tester, {'running': 0, 'waiting': 3, 'latest': 'r1'});
      expect(find.text('확인'), findsOneWidget);
      expect(find.textContaining('자동화 작업이 끝났어요'), findsOneWidget);
      await tester.tap(find.text('확인하러 가기'));
      await tester.pump();
      expect(ctrl.view, Screen.automation);
    });
  });
}
