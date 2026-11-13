#ifndef RUNNER_WINDOW_STATE_H_
#define RUNNER_WINDOW_STATE_H_

#include <windows.h>

#include <string>

// 실행 파일 경로마다 다른 짧은 이름. 한 번만 실행 · 창 위치를 실행 파일마다 따로 둔다
// (실제 앱과 확인용 사본을 동시에 켤 수 있게, 11/13 계획).
std::wstring InstanceKey();

// 같은 실행 파일이 이미 떠 있으면 그 창을 앞으로 부르고 참을 돌려준다. 이때 이 프로세스는 끝낸다.
bool HandOffToRunningInstance(const std::wstring& key);

// 떠 있는 창이 받는 «앞으로 나와» 메시지 번호
UINT ShowMessage(const std::wstring& key);

// 창 크기 · 위치 · 최대화 여부. HKCU\Software\AIAgency\Window 에 실행 파일마다 둔다.
// 저장한 위치가 지금 연결된 모니터에 걸치지 않으면 거짓(기본 크기로 연다).
bool LoadPlacement(const std::wstring& key, WINDOWPLACEMENT* placement, bool* maximized);
void SavePlacement(const std::wstring& key, HWND window, bool maximized);

#endif  // RUNNER_WINDOW_STATE_H_
