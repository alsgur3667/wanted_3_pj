/// 앱 버전. 배포본을 만드는 스크립트가 pubspec.yaml 의 version 을 `--dart-define=APP_VERSION=` 으로 넣는다(11/16).
/// 그냥 빌드하면 «dev» 다.
const appVersion = String.fromEnvironment('APP_VERSION', defaultValue: 'dev');
