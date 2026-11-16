import 'dart:async';
import 'dart:convert';

import 'package:http/http.dart' as http;

import 'events.dart';
import 'sse.dart';

class HostException implements Exception {
  HostException(this.message, [this.status]);
  final String message;
  final int? status;

  @override
  String toString() => message;
}

/// localhost 에이전트 호스트 클라이언트. 모든 요청에 `X-Agent-Host: 1`을 붙인다
/// (호스트가 다른 웹사이트의 요청을 막는 장치). 계정을 고른 뒤에는 `X-Agency-Account`로 «지금 누구인지»를 알린다.
/// 서버 호스트(팀 채팅)는 로그인 토큰을 요구하므로, 로그인 뒤에는 `Authorization: Bearer <토큰>`도 붙인다.
class HostClient {
  HostClient({this.baseUrl = defaultUrl, http.Client? client, this.readTimeout = const Duration(seconds: 15)}) : _http = client ?? http.Client();

  /// 실행할 때 `--dart-define=HOST_URL=http://127.0.0.1:8766` 으로 바꾼다(서버 호스트 터널). 없으면 내 PC 호스트
  static const defaultUrl = String.fromEnvironment('HOST_URL', defaultValue: 'http://127.0.0.1:8765');

  /// 파일 정리 · 내 대화를 맡는 내 PC 호스트. `--dart-define=LOCAL_HOST_URL=...` 로 바꾼다
  static const localUrl = String.fromEnvironment('LOCAL_HOST_URL', defaultValue: 'http://127.0.0.1:8765');

  final String baseUrl;
  final http.Client _http;

  /// 자동화 기록을 읽을 때 기다리는 시간. 답이 없는 호스트에 폴링이 묶이지 않게 한다
  final Duration readTimeout;

  /// 지금 고른 데모 계정 id. 비밀번호는 없다(시연용).
  String? account;

  /// 로그인 세션 토큰. 로컬 호스트는 확인하지 않고, 서버 호스트는 이것으로 사람을 정한다. 메모리에만 둔다
  String? token;

  Map<String, String> get _headers => {
        'X-Agent-Host': '1',
        'Content-Type': 'application/json',
        'X-Agency-Account': ?account,
        'Authorization': ?(token == null ? null : 'Bearer $token'),
      };

  Uri _u(String path, [Map<String, String>? query]) => Uri.parse('$baseUrl$path').replace(queryParameters: query);

  Future<bool> health() async {
    try {
      final r = await _http.get(_u('/health')).timeout(const Duration(seconds: 2));
      return r.statusCode == 200;
    } catch (_) {
      return false;
    }
  }

  Future<dynamic> _json(Future<http.Response> request) async {
    final r = await request;
    final body = r.body.isEmpty ? null : jsonDecode(utf8.decode(r.bodyBytes));
    if (r.statusCode >= 400) {
      throw HostException(body is Map && body['detail'] != null ? body['detail'].toString() : 'HTTP ${r.statusCode}',
          r.statusCode);
    }
    return body;
  }

  // 자동화 작업 기록(로컬 호스트). 읽기만 한다
  Future<Map<String, dynamic>> automationSummary() async =>
      await _json(_http.get(_u('/automation/summary'), headers: _headers).timeout(readTimeout)) as Map<String, dynamic>;

  Future<Map<String, dynamic>> automationRun(String id) async =>
      await _json(_http.get(_u('/automation/runs/$id'), headers: _headers).timeout(readTimeout)) as Map<String, dynamic>;

  Future<String> automationReport(String id) async =>
      (await _json(_http.get(_u('/automation/runs/$id/report'), headers: _headers).timeout(readTimeout)) as Map<String, dynamic>)['text'] as String;

  Future<Map<String, dynamic>> automationJob(String id) async =>
      await _json(_http.get(_u('/automation/jobs/$id'), headers: _headers).timeout(readTimeout)) as Map<String, dynamic>;

  Future<Map<String, dynamic>> automationTools(String id, int after) async =>
      await _json(_http.get(_u('/automation/jobs/$id/tools', {'after': '$after'}), headers: _headers).timeout(readTimeout)) as Map<String, dynamic>;

  Future<List<Map<String, dynamic>>> automationProblems(String id) async =>
      (await _json(_http.get(_u('/automation/jobs/$id/problems'), headers: _headers).timeout(readTimeout)) as List).cast<Map<String, dynamic>>();

  Future<Map<String, dynamic>> automationCall(String id, int call, String kind) async =>
      await _json(_http.get(_u('/automation/jobs/$id/calls/$call/$kind'), headers: _headers).timeout(readTimeout)) as Map<String, dynamic>;

  // 끝난 뒤 · 기록 탭 · 오판 · 화면 대조 그림(11/08)
  Future<Map<String, dynamic>> automationHistory({String? repo, int? days}) async {
    final query = {if (repo != null) 'repo': repo, if (days != null) 'days': '$days'};
    return await _json(_http.get(_u('/automation/history', query.isEmpty ? null : query), headers: _headers).timeout(readTimeout)) as Map<String, dynamic>;
  }

  Future<Map<String, dynamic>> automationReview(String id) async =>
      await _json(_http.get(_u('/automation/runs/$id/review'), headers: _headers).timeout(readTimeout)) as Map<String, dynamic>;

  /// PR 상태를 GitHub 에서 다시 읽는다. gh 호출이라 조금 오래 걸린다
  Future<Map<String, dynamic>> automationPr(String id) async =>
      await _json(_http.get(_u('/automation/runs/$id/pr'), headers: _headers).timeout(const Duration(seconds: 70))) as Map<String, dynamic>;

  /// 승인 병합. 호스트가 병합 직전 PR 을 다시 읽어 [commit] 과 다르면 409 로 거절한다
  Future<Map<String, dynamic>> mergeRun(String id, String method, String commit, {bool ownerOk = false}) async =>
      await _json(_http
          .post(_u('/automation/runs/$id/merge'), headers: {..._headers, 'Content-Type': 'application/json'},
              body: jsonEncode({'method': method, 'commit': commit, 'owner_ok': ownerOk}))
          .timeout(const Duration(seconds: 150))) as Map<String, dynamic>;

  Future<Map<String, dynamic>> retryJob(String id, String note, int attempts) => _post('/automation/jobs/$id/retry', {'note': note, 'attempts': attempts});

  Future<Map<String, dynamic>> markMisjudged(String id, int n, String note) => _post('/automation/jobs/$id/problems/$n/misjudged', {'note': note});

  Future<Map<String, dynamic>> automationShots(String id, int attempt) async =>
      await _json(_http.get(_u('/automation/jobs/$id/shots/$attempt'), headers: _headers).timeout(readTimeout)) as Map<String, dynamic>;

  Future<List<int>> automationShot(String id, int attempt, String name) async {
    final r = await _http.get(_u('/automation/jobs/$id/shots/$attempt/${Uri.encodeComponent(name)}'), headers: _headers).timeout(readTimeout);
    if (r.statusCode >= 400) throw HostException('그림을 읽지 못했다', r.statusCode);
    return r.bodyBytes;
  }

  /// 포기 작업 판단 자료(11/09 설계 «사람 판단 화면»)
  Future<Map<String, dynamic>> automationJudge(String id) async =>
      await _json(_http.get(_u('/automation/jobs/$id/judge'), headers: _headers).timeout(readTimeout)) as Map<String, dynamic>;

  /// merge(그 묶음 브랜치로 PR 열기) · discard(작업 브랜치 지우기)
  Future<Map<String, dynamic>> automationJudgeDecide(String id, String decision) => _post('/automation/jobs/$id/judge', {'decision': decision});

  /// 판단 화면 그림. kind 는 ref(원본) · shot(마지막 촬영) · before(이슈 전)
  Future<List<int>> automationJobImage(String id, String kind, String name) async {
    final r = await _http.get(_u('/automation/jobs/$id/images/$kind/${Uri.encodeComponent(name)}'), headers: _headers).timeout(readTimeout);
    if (r.statusCode >= 400) throw HostException('그림을 읽지 못했다', r.statusCode);
    return r.bodyBytes;
  }

  Future<String> automationView() async =>
      (await _json(_http.get(_u('/automation/view'), headers: _headers).timeout(readTimeout)) as Map<String, dynamic>)['view'] as String;

  Future<void> automationSetView(String view) async =>
      await _json(_http.put(_u('/automation/view'), headers: _headers, body: jsonEncode({'view': view})));

  Future<String> officeLayout() async =>
      (await _json(_http.get(_u('/automation/office-layout'), headers: _headers).timeout(readTimeout)) as Map<String, dynamic>)['layout'] as String;

  /// 사무실 연출 재생('on') · 일시정지('off')(11/11)
  Future<String> officeMotion() async =>
      (await _json(_http.get(_u('/automation/office-motion'), headers: _headers).timeout(readTimeout)) as Map<String, dynamic>)['motion'] as String;

  Future<void> setOfficeMotion(String motion) async => await _json(
      _http.put(_u('/automation/office-motion'), headers: _headers, body: jsonEncode({'motion': motion})).timeout(readTimeout));

  Future<void> setOfficeLayout(String layout) async => await _json(
      _http.put(_u('/automation/office-layout'), headers: _headers, body: jsonEncode({'layout': layout})).timeout(readTimeout));

  // 방향 맡기기(11/08). 기록을 만들고 바꾸면 호스트가 실행기를 띄운다
  Future<Map<String, dynamic>> _post(String path, [Map<String, dynamic>? body]) async =>
      await _json(_http.post(_u(path), headers: {..._headers, 'Content-Type': 'application/json'}, body: jsonEncode(body ?? {}))
          .timeout(readTimeout)) as Map<String, dynamic>;

  Future<Map<String, dynamic>> automationOptions() async =>
      await _json(_http.get(_u('/automation/options'), headers: _headers).timeout(readTimeout)) as Map<String, dynamic>;

  Future<Map<String, dynamic>> addAutomationRepo(String path) => _post('/automation/repos', {'path': path});

  // GitHub 에서 가져오기(11/12). 받을 기본 위치는 앱이 정하지 않는다. 사용자가 고른 곳을 호스트가 저장한다
  Future<String?> cloneRoot() async =>
      ((await _json(_http.get(_u('/automation/clone-root'), headers: _headers).timeout(readTimeout))) as Map)['root'] as String?;

  Future<String> setCloneRoot(String root) async => ((await _json(_http
          .put(_u('/automation/clone-root'), headers: {..._headers, 'Content-Type': 'application/json'}, body: jsonEncode({'root': root}))
          .timeout(readTimeout))) as Map)['root'] as String;

  Future<List<Map<String, dynamic>>> githubRepos() async =>
      (((await _json(_http.get(_u('/automation/github/repos'), headers: _headers).timeout(const Duration(minutes: 2)))) as Map)['repos'] as List)
          .cast<Map<String, dynamic>>();

  Future<Map<String, dynamic>> startClone(String slug, String dest, {bool rememberRoot = false}) =>
      _post('/automation/clones', {'slug': slug, 'dest': dest, 'remember_root': rememberRoot});

  Future<Map<String, dynamic>> cloneStatus(String id) async =>
      await _json(_http.get(_u('/automation/clones/$id'), headers: _headers).timeout(readTimeout)) as Map<String, dynamic>;

  /// 목록에서 뺄 때 폴더도 지울 수 있는지: 커밋하지 않은 변경 · 올리지 않은 커밋 · stash · 지우지 않는 이유(11/12)
  Future<Map<String, dynamic>> repoState(String path) async =>
      await _json(_http.get(_u('/automation/repos/state', {'path': path}), headers: _headers).timeout(const Duration(seconds: 90)))
          as Map<String, dynamic>;

  /// 폴더를 윈도우 휴지통으로 보내고 목록에서 뺀다. 호스트가 지우기 직전에 상태를 다시 본다
  Future<Map<String, dynamic>> trashRepo(String path) async =>
      await _json(_http
          .post(_u('/automation/repos/trash'), headers: {..._headers, 'Content-Type': 'application/json'}, body: jsonEncode({'path': path}))
          .timeout(const Duration(minutes: 2))) as Map<String, dynamic>;

  /// 앱 기록에서만 뺀다. 폴더와 GitHub 저장소는 그대로 둔다(11/12)
  Future<Map<String, dynamic>> forgetAutomationRepo(String path) async => await _json(_http
      .delete(_u('/automation/repos'), headers: {..._headers, 'Content-Type': 'application/json'}, body: jsonEncode({'path': path}))
      .timeout(readTimeout)) as Map<String, dynamic>;

  // 자동화 홈 · 이슈 맡기기 · 대기열(11/11)
  /// [refresh] 면 호스트가 기억한 GitHub 상태를 버리고 다시 읽는다(«GitHub 와 맞춰 보기», 11/13)
  Future<Map<String, dynamic>> automationHome({bool refresh = false}) async =>
      await _json(_http.get(_u('/automation/home', refresh ? const {'refresh': '1'} : null), headers: _headers).timeout(readTimeout))
          as Map<String, dynamic>;

  Future<List<Map<String, dynamic>>> automationIssues(String repo) async =>
      ((await _json(_http.get(_u('/automation/issues', {'repo': repo}), headers: _headers).timeout(readTimeout))) as List)
          .cast<Map<String, dynamic>>();

  /// 이슈 하나의 본문 미리보기(11/11)
  Future<Map<String, dynamic>> automationIssue(String repo, int number) async =>
      await _json(_http.get(_u('/automation/issues/$number', {'repo': repo}), headers: _headers).timeout(readTimeout)) as Map<String, dynamic>;

  Future<Map<String, dynamic>> createIssue(String repo, String title, String body) =>
      _post('/automation/issues', {'repo': repo, 'title': title, 'body': body});

  Future<Map<String, dynamic>> assignIssues(String repo, List<int> issues, Map<String, String> models, int parallel) =>
      _post('/automation/assign', {'repo': repo, 'issues': issues, 'models': models, 'parallel': parallel});

  /// 아직 시작하지 않은 맡긴 묶음을 대기열에서 뺀다. 저장소 이름의 «/» 는 «--» 로 보낸다
  Future<Map<String, dynamic>> removeQueued(String slug, String entry) async => await _json(
      _http.delete(_u('/automation/queue/${slug.replaceFirst('/', '--')}/$entry'), headers: _headers).timeout(readTimeout)) as Map<String, dynamic>;

  Future<Map<String, dynamic>> startDirection(Map<String, dynamic> body) => _post('/automation/directions', body);

  /// 앱 «의견 보내기»(11/16): zip 에 담길 파일 이름 → 내용. 저장하지 않는다
  Future<Map<String, dynamic>> feedbackPreview(String text, String appVersion, {required bool includeLog}) async =>
      ((await _post('/feedback/preview', {'text': text, 'app_version': appVersion, 'include_log': includeLog}))['files'] as Map)
          .cast<String, dynamic>();

  /// 고른 폴더 [dest] 에 zip 을 저장하고 그 경로를 돌려준다
  Future<String> feedbackBundle(String text, String appVersion, {required bool includeLog, required String dest}) async =>
      (await _post('/feedback/bundle', {'text': text, 'app_version': appVersion, 'include_log': includeLog, 'dest': dest}))['path'] as String;

  /// 앱을 완전히 종료할 때 자동화 작업을 모두 멈춘다(11/13). 다음에 켜면 홈에서 이어서 하거나 처음부터 다시 한다
  Future<Map<String, dynamic>> pauseAll() => _post('/automation/pause-all', {'reason': 'app_exit'});

  /// 앱을 끄면서 멈춘 대기열을 다시 돌린다. [fresh] 면 끊긴 이슈를 처음부터 한다
  Future<Map<String, dynamic>> releaseHeld(String slug, {required bool fresh}) => _post('/automation/queues/release', {'slug': slug, 'fresh': fresh});

  /// 앱을 끄면서 멈춘 대기열에서 끊긴 항목만 뺀다
  Future<Map<String, dynamic>> discardHeld(String slug) => _post('/automation/queues/discard', {'slug': slug});

  Future<List<Map<String, dynamic>>> directions({int limit = 20}) async =>
      (await _json(_http.get(_u('/automation/directions', {'limit': '$limit'}), headers: _headers).timeout(readTimeout)) as List)
          .cast<Map<String, dynamic>>();

  Future<Map<String, dynamic>> direction(String id) async =>
      await _json(_http.get(_u('/automation/directions/$id'), headers: _headers).timeout(readTimeout)) as Map<String, dynamic>;

  Future<Map<String, dynamic>> approveChunk(String id, int chunk, List<Map<String, dynamic>> issues) =>
      _post('/automation/directions/$id/approve', {'chunk': chunk, 'issues': issues});

  Future<Map<String, dynamic>> replanDirection(String id, String note) => _post('/automation/directions/$id/replan', {'note': note});

  Future<Map<String, dynamic>> chooseSwitch(String id, String choice, String note) =>
      _post('/automation/directions/$id/choice', {'choice': choice, 'note': note});

  Future<Map<String, dynamic>> setPrUnit(String id, String unit) => _post('/automation/directions/$id/pr-unit', {'unit': unit});

  Future<Map<String, dynamic>> stopDirection(String id, String when) => _post('/automation/directions/$id/stop', {'when': when});

  Future<Map<String, dynamic>> resumeDirection(String id) => _post('/automation/directions/$id/resume');

  Future<Map<String, dynamic>> agents([String? presetId]) async =>
      await _json(_http.get(_u('/agents', presetId == null ? null : {'preset_id': presetId}), headers: _headers))
          as Map<String, dynamic>;

  Future<Map<String, dynamic>> saveSettings(String agentId, Map<String, dynamic> values) async =>
      await _json(_http.put(_u('/agents/$agentId/settings'), headers: _headers, body: jsonEncode({'values': values})))
          as Map<String, dynamic>;

  Future<List<dynamic>> presets() async => await _json(_http.get(_u('/presets'), headers: _headers)) as List;

  /// 내 대화(프로젝트 밖). archived 면 보관함의 대화
  Future<List<dynamic>> conversations({bool archived = false}) async =>
      await _json(_http.get(_u('/conversations', archived ? {'archived': 'true'} : null), headers: _headers)) as List;

  /// 내 대화를 보관함에 넣거나(true) 되돌린다(false)
  Future<void> archiveConversation(String id, bool archived) async => await _json(
      _http.put(_u('/conversations/$id/archive'), headers: _headers, body: jsonEncode({'archived': archived})));

  /// 보관함의 대화를 완전히 지운다(되돌릴 수 없다)
  Future<void> deleteConversation(String id) async =>
      await _json(_http.delete(_u('/conversations/$id'), headers: _headers));

  Future<Map<String, dynamic>> conversation(String id) async =>
      await _json(_http.get(_u('/conversations/$id'), headers: _headers)) as Map<String, dynamic>;

  Future<Map<String, dynamic>> createConversation(String presetId) async =>
      await _json(_http.post(_u('/conversations'), headers: _headers, body: jsonEncode({'preset_id': presetId})))
          as Map<String, dynamic>;

  /// 데모 로그인. 맞으면 계정, 틀리면 HostException(401)
  Future<Map<String, dynamic>> login(String id, String password) async => await _json(
          _http.post(_u('/login'), headers: _headers, body: jsonEncode({'id': id, 'password': password})))
      as Map<String, dynamic>;

  /// «로컬로 사용하기»(11/09): 내 PC 호스트의 로컬 계정(없으면 호스트가 만든다). 서버 호스트는 403
  Future<Map<String, dynamic>> localAccount() async =>
      await _json(_http.post(_u('/accounts/local'), headers: _headers)) as Map<String, dynamic>;

  /// 홈의 최근 대화: 내 대화 + 내가 속한 프로젝트의 채널 · 팀 채팅
  Future<List<dynamic>> recent() async => await _json(_http.get(_u('/recent'), headers: _headers)) as List;

  /// 모델이 답하는지, 서버 GPU 숫자(연결 전이면 이유만)
  Future<Map<String, dynamic>> status() async =>
      await _json(_http.get(_u('/status'), headers: _headers)) as Map<String, dynamic>;

  /// 시연 기록 정리: 지울 목록 {github: {repo, issues}, notion: {target, pages}, problems}. 지우지 않는다
  Future<Map<String, dynamic>> demoResetPlan() async =>
      await _json(_http.get(_u('/demo/reset'), headers: _headers)) as Map<String, dynamic>;

  /// 목록 안의 것만 지운다(GitHub 이슈 삭제 · Notion 휴지통). {deleted, archived, failed, problems}
  Future<Map<String, dynamic>> demoReset(List<int> numbers, List<String> pageIds) async => await _json(_http.post(
          _u('/demo/reset'), headers: _headers, body: jsonEncode({'numbers': numbers, 'page_ids': pageIds})))
      as Map<String, dynamic>;

  /// 모델 전환(CLI · 서버 · GPT · 자동): {choice, options: [{id, label, model, where}], used}. 바꿀 수 없는 호스트면 options 가 빈다
  Future<Map<String, dynamic>> modelChoice() async =>
      await _json(_http.get(_u('/model/choice'), headers: _headers)) as Map<String, dynamic>;

  /// 모델을 고른다. 호스트가 저장해 다음 실행에도 쓴다(host/.env 에 LLM_DEFAULT 가 있으면 그 값이 앞선다)
  Future<Map<String, dynamic>> setModelChoice(String choice) async => await _json(
          _http.put(_u('/model/choice'), headers: _headers, body: jsonEncode({'choice': choice})))
      as Map<String, dynamic>;

  /// CLI 모델(haiku · sonnet · opus): {available, alias, options}
  Future<Map<String, dynamic>> cliModel() async =>
      await _json(_http.get(_u('/model/cli'), headers: _headers)) as Map<String, dynamic>;

  /// CLI 모델을 고른다. 호스트가 저장해 다음 실행에도 쓴다
  Future<Map<String, dynamic>> setCliModel(String alias) async => await _json(
          _http.put(_u('/model/cli'), headers: _headers, body: jsonEncode({'alias': alias})))
      as Map<String, dynamic>;

  Future<List<dynamic>> accounts() async => await _json(_http.get(_u('/accounts'), headers: _headers)) as List;

  Future<List<dynamic>> trackers() async => await _json(_http.get(_u('/trackers'), headers: _headers)) as List;

  Future<List<dynamic>> projects() async => await _json(_http.get(_u('/projects'), headers: _headers)) as List;

  /// 프로젝트 만들기(id 없음) · 고치기(id 있음). body: name · guide · members
  Future<Map<String, dynamic>> saveProject(Map<String, dynamic> body, {String? id}) async => await _json(id == null
      ? _http.post(_u('/projects'), headers: _headers, body: jsonEncode(body))
      : _http.put(_u('/projects/$id'), headers: _headers, body: jsonEncode(body))) as Map<String, dynamic>;

  /// 내가 이 프로젝트에서 쓰는 작업 도구(github · jira · notion · confluence · slack · none)와 연결 대상
  Future<Map<String, dynamic>> saveConnection(String projectId, String tracker, String target) async => await _json(
      _http.put(_u('/projects/$projectId/connection'),
          headers: _headers, body: jsonEncode({'tracker': tracker, 'target': target}))) as Map<String, dynamic>;

  /// 내 작업 도구로 실제 한 번 읽어 본다. {ok, message}
  Future<Map<String, dynamic>> checkConnection(String projectId) async =>
      await _json(_http.post(_u('/projects/$projectId/connection/check'), headers: _headers)) as Map<String, dynamic>;

  /// 토큰으로 볼 수 있는 연결 대상 목록(지금은 Notion 데이터베이스만). {items: [{id, title, url}], message}
  Future<Map<String, dynamic>> trackerTargets(String kind) async =>
      await _json(_http.get(_u('/trackers/$kind/targets'), headers: _headers)) as Map<String, dynamic>;

  /// 도구별 토큰 입력칸과 저장 여부(비밀값은 오지 않는다). {writable, kinds: {kind: [필드]}}
  Future<Map<String, dynamic>> credentials() async =>
      await _json(_http.get(_u('/credentials'), headers: _headers)) as Map<String, dynamic>;

  /// 토큰을 저장한다(빈 값은 지운다). 내 PC 호스트만 받는다
  Future<Map<String, dynamic>> saveCredentials(String kind, Map<String, String> values) async => await _json(
      _http.put(_u('/credentials/$kind'), headers: _headers, body: jsonEncode({'values': values}))) as Map<String, dynamic>;

  Future<Map<String, dynamic>> createChannel(String projectId, String name) async => await _json(
          _http.post(_u('/projects/$projectId/channels'), headers: _headers, body: jsonEncode({'name': name})))
      as Map<String, dynamic>;

  /// 홈 프로젝트 일정(GitHub 마일스톤). {milestones, plain_pending, message?, error?}. 글은 호스트가 내 역할 말투로 만들어 준다
  Future<Map<String, dynamic>> schedule(String projectId) async =>
      await _json(_http.get(_u('/projects/$projectId/schedule'), headers: _headers)) as Map<String, dynamic>;

  /// 새 일정. dueOn 은 YYYY-MM-DD(없으면 마감일 없음)
  Future<Map<String, dynamic>> createSchedule(String projectId,
          {required String title, String? dueOn, String description = ''}) async =>
      await _json(_http.post(_u('/projects/$projectId/schedule'),
          headers: _headers,
          body: jsonEncode({'title': title, 'due_on': dueOn, 'description': description}))) as Map<String, dynamic>;

  /// 일정 이름 · 마감일 · 설명 고치기. dueOn null 은 마감일 지우기.
  /// description 이 null 이면 보내지 않는다(호스트가 지금 설명을 그대로 둔다)
  Future<Map<String, dynamic>> updateSchedule(String projectId, int number,
          {required String title, String? dueOn, String? description = ''}) async =>
      await _json(_http.put(_u('/projects/$projectId/schedule/$number'),
          headers: _headers,
          body: jsonEncode({'title': title, 'due_on': dueOn, 'description': ?description}))) as Map<String, dynamic>;

  /// 아직 일정이 없는 열린 할 일. [{number, title}]
  Future<List<dynamic>> scheduleCandidates(String projectId) async =>
      await _json(_http.get(_u('/projects/$projectId/schedule/candidates'), headers: _headers)) as List;

  Future<void> addScheduleItems(String projectId, int number, List<int> issueNumbers) async => await _json(_http.post(
      _u('/projects/$projectId/schedule/$number/items'),
      headers: _headers,
      body: jsonEncode({'issue_numbers': issueNumbers})));

  /// AI 매니저의 순서 제안. {ok: true, items: [{number, title, reason}]} 또는 {ok: false, message}. GitHub에는 쓰지 않는다
  Future<Map<String, dynamic>> suggestOrder(String projectId, int number) async =>
      await _json(_http.post(_u('/projects/$projectId/schedule/$number/order/suggest'), headers: _headers))
          as Map<String, dynamic>;

  /// 정한 순서를 우선 1 · 우선 2 … 라벨로 남긴다
  Future<void> saveOrder(String projectId, int number, List<int> issueNumbers) async => await _json(_http.put(
      _u('/projects/$projectId/schedule/$number/order'),
      headers: _headers,
      body: jsonEncode({'issue_numbers': issueNumbers})));

  /// 같은 PC에 Windows 고르기 창을 띄운다(images: 이미지 여러 장, folder: 폴더 하나). 취소하면 빈 목록
  Future<List<String>> pick(String kind) async {
    final body = await _json(_http.post(_u('/pick'), headers: _headers, body: jsonEncode({'kind': kind}))) as Map;
    return [for (final p in body['paths'] as List) p as String];
  }

  /// 화면(파일 정리 · 검색)에서 도구를 바로 부른다. preview면 미리보기만
  Future<Map<String, dynamic>> runTool(String agent, String tool, Map<String, dynamic> args, {bool preview = false}) async =>
      await _json(_http.post(_u('/tools/$agent/$tool'),
          headers: _headers, body: jsonEncode({'args': args, 'preview': preview}))) as Map<String, dynamic>;

  /// 첨부 이미지 미리보기 주소(헤더 없이 연다)
  String uploadUrl(String id) => '$baseUrl/uploads/$id';

  /// 내 PC 호스트: 이미지를 복사하고 글자(OCR)를 읽는다 → {id, name, text, error}
  Future<Map<String, dynamic>> prepareImage(String path) async =>
      await _json(_http.post(_u('/attachments/prepare'), headers: _headers, body: jsonEncode({'path': path})))
          as Map<String, dynamic>;

  /// 저장된 첨부의 내용(바이트)
  Future<List<int>> download(String id) async {
    final r = await _http.get(_u('/uploads/$id'), headers: _headers); // 녹음은 헤더가 있어야 내준다
    if (r.statusCode >= 400) throw HostException('첨부를 읽지 못했다 (HTTP ${r.statusCode})', r.statusCode);
    return r.bodyBytes;
  }

  /// 대화의 메시지를 모두 지운다(시연 앱 «대화 비우기», 내 PC 호스트에서만 된다) → 지운 수
  Future<int> clearMessages(String conversationId) async {
    final r = await _json(_http.delete(_u('/conversations/$conversationId/messages'), headers: _headers));
    return (r as Map)['removed'] as int? ?? 0;
  }

  /// 저장된 첨부를 지운다(팀 서버에 올린 뒤 내 PC 의 녹음 복사본)
  Future<void> deleteUpload(String id) async {
    await _json(_http.delete(_u('/uploads/$id'), headers: _headers));
  }

  /// 팀 서버 호스트: 이미지 내용과 읽은 글자를 올린다 → {id, name, text, error}
  Future<Map<String, dynamic>> uploadImage(String name, List<int> bytes, String text, String? error) async =>
      await _json(_http.post(_u('/uploads'),
          headers: _headers,
          body: jsonEncode({'name': name, 'data': base64Encode(bytes), 'text': text, 'error': error}))) as Map<String, dynamic>;

  /// 내 PC 호스트의 정리 요약(숫자만). 꺼져 있으면 summary 가 null
  Future<Map<String, dynamic>> localSummary() async =>
      await _json(_http.get(_u('/local-summary'), headers: _headers)) as Map<String, dynamic>;

  Future<void> setLocalSummary(bool enabled) async {
    await _json(_http.put(_u('/local-summary/setting'), headers: _headers, body: jsonEncode({'enabled': enabled})));
  }

  /// 처리 기록 보기(호스트 설정). 켜면 이 호스트를 쓰는 모든 앱에 답마다 처리 기록이 온다
  Future<bool> turnLog() async =>
      ((await _json(_http.get(_u('/turn-log/setting'), headers: _headers)) as Map)['enabled'] as bool?) ?? false;

  Future<void> setTurnLog(bool enabled) async {
    await _json(_http.put(_u('/turn-log/setting'), headers: _headers, body: jsonEncode({'enabled': enabled})));
  }

  /// 팀 서버 호스트에 요약을 올린다(로그인 토큰 필요)
  Future<void> reportSummary(Map<String, dynamic> summary) async {
    await _json(_http.post(_u('/reports/local-summary'), headers: _headers, body: jsonEncode(summary)));
  }

  /// 메시지를 보내고 답을 이벤트로 받는다. 구독을 끊으면 바로 연결을 닫는다(답 멈추기 — 호스트 · 모델 생성도 멈춘다)
  Stream<HostEvent> send(String conversationId, String text, String presetId,
      {List<String> images = const [], List<String> imageIds = const [], List<String> audioIds = const []}) {
    final request = http.Request('POST', _u('/conversations/$conversationId/messages'))
      ..headers.addAll(_headers)
      ..body = jsonEncode({'text': text, 'preset_id': presetId, 'images': images, 'image_ids': imageIds, 'audio_ids': audioIds});
    StreamSubscription<String>? lines;
    var cancelled = false;
    late final StreamController<HostEvent> out;
    out = StreamController<HostEvent>(
      onListen: () async {
        try {
          final response = await _http.send(request);
          if (response.statusCode >= 400) {
            // 호스트의 안내(예: 녹음은 @매니저 와 함께 보낸다)를 그대로 보인다
            final raw = utf8.decode(await response.stream.toBytes(), allowMalformed: true);
            Object? detail;
            try {
              final body = jsonDecode(raw);
              detail = body is Map ? body['detail'] : null;
            } on FormatException {
              detail = null;
            }
            throw HostException(detail?.toString() ?? '메시지를 보내지 못했다 (HTTP ${response.statusCode})', response.statusCode);
          }
          if (cancelled) {
            await response.stream.listen(null).cancel();
            return;
          }
          final parser = SseParser();
          lines = response.stream.transform(utf8.decoder).transform(const LineSplitter()).listen((line) {
            final got = parser.feed(line);
            if (got != null) out.add(HostEvent.fromSse(got.$1, jsonDecode(got.$2) as Map<String, dynamic>));
          }, onError: out.addError, onDone: out.close);
        } catch (e, st) {
          if (!out.isClosed) {
            out.addError(e, st);
            await out.close();
          }
        }
      },
      onCancel: () {
        cancelled = true;
        return lines?.cancel();
      },
    );
    return out.stream;
  }

  /// 승인 결정을 보낸다. note 는 거절에 실어 보내는 고칠 말(매니저가 같은 단계에서 반영한다)
  Future<void> approve(String approvalId, bool approve, {String? note}) async {
    await _json(_http.post(_u('/approvals/$approvalId'),
        headers: _headers, body: jsonEncode({'approve': approve, 'note': ?note})));
  }
}
