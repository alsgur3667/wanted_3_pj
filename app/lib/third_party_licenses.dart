import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';

const officeJsPackage = 'office.js (Charonyuu/whatsmyagentdoing)';

bool _done = false;

/// 앱에 쓴 제3자 소스의 라이선스를 라이선스 화면에 등록한다. 여러 번 불러도 한 번만 등록한다.
void registerThirdPartyLicenses() {
  if (_done) return;
  _done = true;
  LicenseRegistry.addLicense(() async* {
    final text = await rootBundle.loadString('assets/licenses/office_js_LICENSE.txt');
    yield LicenseEntryWithLineBreaks([officeJsPackage], text);
  });
}
