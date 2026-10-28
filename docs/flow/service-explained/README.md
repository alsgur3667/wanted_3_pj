# 서비스 AI 동작 설명

[ai-service-explained.html](ai-service-explained.html)을 브라우저에서 열면 요청별 처리 순서, 직군별 답변, 모델 사용 위치와 코드 근거를 볼 수 있다. 그림과 코드 조각을 HTML 안에 넣으므로 파일 하나로 공유할 수 있다.

코드 확인 기준은 `feat/role-output-quality`의 2026-10-28 작업본이다. 입력 문장과 답변은 설명용 예시다. 실제 모델을 호출해 녹화한 자료는 아니며, 운영 서버에서 실행 중인 모델과 환경 설정은 확인하지 않았다.

## 다시 만들기

Node.js 18 이상이 필요하다. 추가 npm 패키지, Python, 모델 서버와 API 키는 필요하지 않다. 생성기는 저장소의 코드 파일을 읽으며 서비스나 외부 도구를 실행하지 않는다.

저장소 최상위 폴더에서 실행한다.

```sh
node docs/flow/service-explained/build/build_v2.cjs
```

결과는 `docs/flow/service-explained/ai-service-explained.html`에 덮어쓴다. 이미 열어 둔 브라우저에서는 새로고침한다. 실행 명령을 다른 폴더에서 사용할 때에는 스크립트 경로만 맞추면 된다. 생성기 내부의 입력·출력 경로는 스크립트 위치를 기준으로 계산하므로 개인 PC의 폴더 이름에 의존하지 않는다.

## 포함한 파일

```text
service-explained/
├─ README.md
├─ ai-service-explained.html       현재 설명 페이지
└─ build/
   ├─ .gitignore
   ├─ build_v2.cjs                현재 페이지 생성기와 코드 근거 범위
   ├─ build_report.py             첫 버전 보관용 생성기
   ├─ ai-service-explained-v1.html 첫 버전 원본
   ├─ source-manifest.json        근거로 읽는 파일과 내용 식별값
   ├─ v2-style.css · v2-client.js  기본 화면과 이동 동작
   ├─ v3-role-style.css · v3-roles.js   직군별 설명
   └─ v4-model-style.css · v4-models.js 모델 지도와 흐름별 모델 표시
```

`v2`·`v3`·`v4`는 파일을 나눌 때 붙인 이름이다. 현재 페이지는 세 묶음을 모두 사용한다. `ai-service-explained-v1.html`은 처음 만든 판을 보관한 파일이므로 현재 구현의 근거로 사용하지 않는다. 현재 페이지의 설명과 코드 근거는 Node 생성기에서 다시 구성한다.

`build_report.py`는 첫 버전을 만든 Python 표준 라이브러리 기반 도구다. 일반적인 갱신에는 실행하지 않는다. 필요할 때 `python docs/flow/service-explained/build/build_report.py`로 보관용 v1 파일을 다시 만들 수 있다. 이 명령은 현재 페이지와 `source-manifest.json`을 덮어쓰지 않는다. 첫 버전의 문장과 구성은 과거 자료이며, Python 파일의 `LEGACY_LINES`는 그 버전의 근거 줄을 옮기는 별도 표다.

## 코드가 바뀌었을 때

생성기는 줄 번호가 가리키는 기능이 여전히 같은지 판단하지 못한다. `source-manifest.json`에 기록한 파일 내용이 바뀌면 기본 명령을 중단한다. 줄바꿈의 CRLF·LF 차이는 무시한다. 번호가 파일 길이를 벗어나거나 시작·끝이 뒤집힌 경우에도 오류로 멈춘다.

1. 오류에 나온 코드 파일을 읽고 설명과 달라진 동작을 확인한다. 함수가 이동했는지, 인자·반환값·승인 절차도 바뀌었는지 살핀다.
2. `build/build_v2.cjs`의 `MOVED` 표를 고친다. 각 항목은 `"기준 시작:기준 끝": [현재 시작, 현재 끝]`이다. 호출부의 기준 번호는 2026-10-27 마지막 분석본을 기준으로 통일했다. 새로 추가한 근거는 추가 당시 번호를 기준으로 쓴다. 표에 없는 범위는 호출부의 번호를 그대로 사용한다.
3. 동작이 바뀌었으면 생성기의 단계 설명도 고친다. 직군별 설명은 `v3-roles.js`, 모델 설명은 생성기의 `payload.models`와 `v4-models.js`를 함께 확인한다. 기준 날짜 `REVIEW_DATE`도 검토한 날짜로 바꾼다.
4. 다음 명령으로 다시 만든다. 근거 범위와 생성 검사를 통과한 경우에만 파일 식별값을 새 코드로 갱신한다.

```sh
node docs/flow/service-explained/build/build_v2.cjs --refresh-manifest
```

예를 들어 앱 메시지 전송의 기준 범위 `431:468`이 현재 코드에서 `465:502`로 옮겨졌다면 다음처럼 적는다. 표의 왼쪽 기준 번호는 바꾸지 않고 오른쪽 현재 번호를 고친다. 단순히 `+34`를 모든 파일에 적용하지 않는다.

```js
const MOVED = {
  "app/lib/state/chat_controller.dart": {
    "431:468": [465, 502]
  }
};
```

`source(file, start, end)`와 `step(..., file, start, end)`가 이 표를 거쳐 실제 코드 조각을 가져온다. 표를 읽는 함수 이름은 `moved`다. 해당 근거를 공유하는 여러 그림은 표 한 곳을 고치면 함께 갱신된다. 새 근거 파일을 추가할 때에는 `source-manifest.json`에 저장소 기준 경로를 추가한다. 식별값 `sha256`은 빈 문자열로 두고, 검토를 마친 뒤 `--refresh-manifest`로 채운다.

재생성 후 브라우저에서 해당 요청과 직군을 고르고, 근거 버튼의 파일·줄 번호·코드가 설명과 맞는지 확인한다. 전체 구조에서 흐름으로 이동하는 링크, 모델 지도, 승인 거절·실행 오류 분기도 확인한다. 마지막으로 기본 명령을 다시 실행해 오류 없이 끝나는지 확인한다.

`--refresh-manifest`는 검토를 대신하지 않는다. 파일 내용의 식별값을 갱신할 뿐, 코드 변화에 맞춰 문장이나 줄 번호를 자동으로 고치지 않는다.

## 생성 중간 파일

다시 만들 때 `build/v2-code-snapshot.json`과 `build/v2-flow-data.json`이 생긴다. 전자는 읽은 코드 사본, 후자는 화면에 넣을 흐름 데이터다. 삭제해도 다음 실행에서 다시 생긴다. 두 파일은 `build/.gitignore`로 제외하며 배포·커밋에 필요하지 않다.

`source-manifest.json`은 검토한 파일을 식별하는 재생성 입력이므로 저장소에 포함한다. `test-tmp/`, `test-sync-tmp/`, 중간 계획 문서와 v2 HTML은 이 묶음에 포함하지 않는다.
