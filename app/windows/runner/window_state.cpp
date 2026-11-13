#include "window_state.h"

#include <cwctype>
#include <cstdint>

namespace {

constexpr wchar_t kPlacementKey[] = L"Software\\AIAgency\\Window";
constexpr LONG kMinSide = 200;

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
  CreateMutexW(nullptr, TRUE, (L"Local\\AIAgency-" + key).c_str());
  if (GetLastError() != ERROR_ALREADY_EXISTS) {
    return false;
  }
  AllowSetForegroundWindow(ASFW_ANY);  // 앞으로 나올 권한을 떠 있는 쪽에 넘긴다
  PostMessageW(HWND_BROADCAST, ShowMessage(key), 0, 0);  // 숨긴 최상위 창도 받는다
  return true;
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

void SavePlacement(const std::wstring& key, HWND window, bool maximized) {
  SavedPlacement saved{};
  saved.placement.length = sizeof(WINDOWPLACEMENT);
  if (!GetWindowPlacement(window, &saved.placement)) {
    return;
  }
  saved.maximized = maximized ? 1 : 0;
  RegSetKeyValueW(HKEY_CURRENT_USER, kPlacementKey, key.c_str(), REG_BINARY, &saved, sizeof(saved));
}
