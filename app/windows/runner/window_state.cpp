#include "window_state.h"

#include <cwctype>
#include <cstdint>

namespace {

constexpr wchar_t kPlacementKey[] = L"Software\\AIAgency\\Window";
constexpr LONG kMinSide = 200;
constexpr DWORD kHandOffWaitMs = 12000;  // 앞 앱이 끝나는 데 걸리는 최대 시간(메뉴 «종료» 10초)보다 조금 길게

struct SavedPlacement {
  WINDOWPLACEMENT placement;
  DWORD maximized;
};

}  // namespace

std::wstring InstanceKey() {
  wchar_t path[MAX_PATH * 4];
  DWORD length = GetModuleFileNameW(nullptr, path, static_cast<DWORD>(sizeof(path) / sizeof(path[0])));
  uint64_t hash = 1469598103934665603ULL;  // FNV-1a
  for (DWORD i = 0; i < length; ++i) {
    hash ^= static_cast<uint64_t>(std::towlower(path[i]));
    hash *= 1099511628211ULL;
  }
  wchar_t text[17];
  swprintf_s(text, L"%016llx", static_cast<unsigned long long>(hash));
  return text;
}

UINT ShowMessage(const std::wstring& key) {
  return RegisterWindowMessageW((L"AIAgency-Show-" + key).c_str());
}

bool HandOffToRunningInstance(const std::wstring& key) {
  // 핸들은 일부러 닫지 않는다. 프로세스가 끝날 때 운영체제가 닫고, 그때까지 «실행 중» 표시가 된다
  HANDLE mutex = CreateMutexW(nullptr, TRUE, (L"Local\\AIAgency-" + key).c_str());
  if (GetLastError() != ERROR_ALREADY_EXISTS) {
    return false;
  }
  AllowSetForegroundWindow(ASFW_ANY);  // 앞으로 나올 권한을 떠 있는 쪽에 넘긴다
  PostMessageW(HWND_BROADCAST, ShowMessage(key), 0, 0);  // 숨긴 최상위 창도 받는다
  // 떠 있는 쪽이 «종료» 하는 중이면 창을 다시 띄우지 않고 끝난다. 그때는 끝나기를 기다렸다가 이쪽이 뜬다(11/13 최종 검토)
  const DWORD waited = mutex ? WaitForSingleObject(mutex, kHandOffWaitMs) : WAIT_TIMEOUT;
  return waited != WAIT_OBJECT_0 && waited != WAIT_ABANDONED;
}

bool LoadPlacement(const std::wstring& key, WINDOWPLACEMENT* placement, bool* maximized) {
  SavedPlacement saved{};
  DWORD size = sizeof(saved);
  if (RegGetValueW(HKEY_CURRENT_USER, kPlacementKey, key.c_str(), RRF_RT_REG_BINARY, nullptr, &saved, &size) != ERROR_SUCCESS ||
      size != sizeof(saved) || saved.placement.length != sizeof(WINDOWPLACEMENT)) {
    return false;
  }
  const RECT& rect = saved.placement.rcNormalPosition;
  if (rect.right - rect.left < kMinSide || rect.bottom - rect.top < kMinSide) {
    return false;
  }
  if (MonitorFromRect(&rect, MONITOR_DEFAULTTONULL) == nullptr) {
    return false;  // 빠진 모니터에 있던 창. 화면 밖에 열지 않는다
  }
  *placement = saved.placement;
  *maximized = saved.maximized != 0;
  return true;
}

void SavePlacement(const std::wstring& key, HWND window) {
  SavedPlacement saved{};
  saved.placement.length = sizeof(WINDOWPLACEMENT);
  if (!GetWindowPlacement(window, &saved.placement)) {
    return;
  }
  // 최대화한 창을 내린 상태(최소화)에서 끝내도 다음에 최대화로 연다
  const bool maximized = IsZoomed(window) ||
                         (IsIconic(window) && (saved.placement.flags & WPF_RESTORETOMAXIMIZED) != 0);
  saved.maximized = maximized ? 1 : 0;
  RegSetKeyValueW(HKEY_CURRENT_USER, kPlacementKey, key.c_str(), REG_BINARY, &saved, sizeof(saved));
}
