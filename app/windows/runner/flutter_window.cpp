#include "flutter_window.h"

#include <flutter/method_result_functions.h>
#include <flutter/standard_method_codec.h>
#include <windowsx.h>

#include <optional>

#include "flutter/generated_plugin_registrant.h"
#include "resource.h"
#include "window_state.h"

namespace {

constexpr UINT kTrayMessage = WM_APP + 1;
constexpr UINT kQuitNow = WM_APP + 2;  // 채널 처리 중에 엔진을 없애지 않게, 끝내기는 메시지로 미룬다
constexpr UINT kTrayId = 1;
constexpr UINT_PTR kQuitTimer = 1;
constexpr UINT kQuitWaitMs = 10000;  // Dart 가 «모두 멈추기» 를 끝내지 못해도 이 시간 뒤에는 끝낸다
constexpr UINT kMenuOpen = 1001;
constexpr UINT kMenuQuit = 1002;
constexpr wchar_t kTip[] = L"AI Agency";
constexpr wchar_t kOpenLabel[] = L"열기";  // 열기
constexpr wchar_t kQuitLabel[] = L"종료";  // 종료

std::wstring Widen(const std::string& text) {
  if (text.empty()) return std::wstring();
  int size = MultiByteToWideChar(CP_UTF8, 0, text.data(), static_cast<int>(text.size()), nullptr, 0);
  std::wstring out(size, L'\0');
  MultiByteToWideChar(CP_UTF8, 0, text.data(), static_cast<int>(text.size()), out.data(), size);
  return out;
}

std::string ArgString(const flutter::EncodableValue* args, const char* name) {
  const auto* map = std::get_if<flutter::EncodableMap>(args);
  if (!map) return std::string();
  auto found = map->find(flutter::EncodableValue(name));
  if (found == map->end()) return std::string();
  const auto* text = std::get_if<std::string>(&found->second);
  return text ? *text : std::string();
}

}  // namespace

FlutterWindow::FlutterWindow(const flutter::DartProject& project, const std::wstring& key)
    : project_(project), key_(key) {}

FlutterWindow::~FlutterWindow() {}

void FlutterWindow::RestorePlacement() {
  WINDOWPLACEMENT placement{};
  bool maximized = false;
  if (!LoadPlacement(key_, &placement, &maximized)) {
    return;
  }
  placement.showCmd = SW_HIDE;  // 첫 화면이 그려질 때 보인다(OnCreate)
  placement.flags = 0;
  SetWindowPlacement(GetHandle(), &placement);
  start_maximized_ = maximized;
}

bool FlutterWindow::OnCreate() {
  if (!Win32Window::OnCreate()) {
    return false;
  }

  RECT frame = GetClientArea();

  // The size here must match the window dimensions to avoid unnecessary surface
  // creation / destruction in the startup path.
  flutter_controller_ = std::make_unique<flutter::FlutterViewController>(
      frame.right - frame.left, frame.bottom - frame.top, project_);
  // Ensure that basic setup of the controller was successful.
  if (!flutter_controller_->engine() || !flutter_controller_->view()) {
    return false;
  }
  RegisterPlugins(flutter_controller_->engine());
  SetChildContent(flutter_controller_->view()->GetNativeWindow());

  channel_ = std::make_unique<flutter::MethodChannel<flutter::EncodableValue>>(
      flutter_controller_->engine()->messenger(), "ai_agency/window",
      &flutter::StandardMethodCodec::GetInstance());
  channel_->SetMethodCallHandler(
      [this](const flutter::MethodCall<flutter::EncodableValue>& call,
             std::unique_ptr<flutter::MethodResult<flutter::EncodableValue>> result) {
        const std::string& method = call.method_name();
        if (method == "hide") {
          HideToTray();
        } else if (method == "quit") {
          Quit();
        } else if (method == "notify") {
          Notify(Widen(ArgString(call.arguments(), "title")), Widen(ArgString(call.arguments(), "body")));
        } else {
          result->NotImplemented();
          return;
        }
        result->Success();
      });

  show_message_ = ShowMessage(key_);
  taskbar_created_ = RegisterWindowMessageW(L"TaskbarCreated");
  AddTrayIcon();

  flutter_controller_->engine()->SetNextFrameCallback([&]() {
    ShowWindow(GetHandle(), start_maximized_ ? SW_SHOWMAXIMIZED : SW_SHOWNORMAL);
  });

  // Flutter can complete the first frame before the "show window" callback is
  // registered. The following call ensures a frame is pending to ensure the
  // window is shown. It is a no-op if the first frame hasn't completed yet.
  flutter_controller_->ForceRedraw();

  return true;
}

void FlutterWindow::OnDestroy() {
  RemoveTrayIcon();
  channel_ = nullptr;
  if (flutter_controller_) {
    flutter_controller_ = nullptr;
  }

  Win32Window::OnDestroy();
}

void FlutterWindow::AddTrayIcon() {
  if (tray_.hIcon) DestroyIcon(tray_.hIcon);
  tray_ = NOTIFYICONDATAW{};
  tray_.cbSize = sizeof(tray_);
  tray_.hWnd = GetHandle();
  tray_.uID = kTrayId;
  tray_.uFlags = NIF_ICON | NIF_MESSAGE | NIF_TIP | NIF_SHOWTIP;
  tray_.uCallbackMessage = kTrayMessage;
  tray_.hIcon = static_cast<HICON>(LoadImageW(GetModuleHandle(nullptr), MAKEINTRESOURCEW(IDI_APP_ICON), IMAGE_ICON,
                                              GetSystemMetrics(SM_CXSMICON), GetSystemMetrics(SM_CYSMICON), 0));
  wcscpy_s(tray_.szTip, kTip);
  tray_added_ = Shell_NotifyIconW(NIM_ADD, &tray_) != FALSE;
  if (tray_added_) {
    tray_.uVersion = NOTIFYICON_VERSION_4;
    Shell_NotifyIconW(NIM_SETVERSION, &tray_);
  }
}

void FlutterWindow::RemoveTrayIcon() {
  if (!tray_added_) return;
  Shell_NotifyIconW(NIM_DELETE, &tray_);
  tray_added_ = false;
  if (tray_.hIcon) {
    DestroyIcon(tray_.hIcon);
    tray_.hIcon = nullptr;
  }
}

void FlutterWindow::Notify(const std::wstring& title, const std::wstring& body) {
  if (!tray_added_) return;
  NOTIFYICONDATAW info = tray_;
  info.uFlags = NIF_INFO;
  wcsncpy_s(info.szInfoTitle, title.c_str(), _TRUNCATE);
  wcsncpy_s(info.szInfo, body.c_str(), _TRUNCATE);
  info.dwInfoFlags = NIIF_INFO;
  Shell_NotifyIconW(NIM_MODIFY, &info);
}

void FlutterWindow::ShowTrayMenu(int x, int y) {
  HMENU menu = CreatePopupMenu();
  AppendMenuW(menu, MF_STRING, kMenuOpen, kOpenLabel);
  AppendMenuW(menu, MF_STRING, kMenuQuit, kQuitLabel);
  SetForegroundWindow(GetHandle());  // 없으면 메뉴 바깥을 눌러도 메뉴가 닫히지 않는다
  UINT chosen = TrackPopupMenu(menu, TPM_RETURNCMD | TPM_NONOTIFY | TPM_RIGHTBUTTON, x, y, 0, GetHandle(), nullptr);
  PostMessageW(GetHandle(), WM_NULL, 0, 0);
  DestroyMenu(menu);
  if (chosen == kMenuOpen) {
    ShowFromTray();
  } else if (chosen == kMenuQuit && !quit_asked_) {  // 두 번 눌러도 기다리는 시간을 늘리지 않는다
    quit_asked_ = true;
    AskDart("quitRequested", true);
    SetTimer(GetHandle(), kQuitTimer, kQuitWaitMs, nullptr);
  }
}

void FlutterWindow::ShowFromTray() {
  HWND window = GetHandle();
  ShowWindow(window, IsIconic(window) ? SW_RESTORE : SW_SHOW);
  SetForegroundWindow(window);
}

void FlutterWindow::SaveIfVisible() {
  HWND window = GetHandle();
  if (window && IsWindowVisible(window)) {
    SavePlacement(key_, window);
  }
}

void FlutterWindow::HideToTray() {
  SaveIfVisible();
  // 알림 영역 아이콘을 달지 못했으면 숨기지 않고 내린다. 숨기면 다시 띄울 길이 없다(11/13 최종 검토)
  ShowWindow(GetHandle(), tray_added_ ? SW_HIDE : SW_MINIMIZE);
}

void FlutterWindow::AskDart(const std::string& method, bool quit_if_missing) {
  if (!channel_) {
    if (quit_if_missing) Quit(); else HideToTray();
    return;
  }
  // Dart 가 아직 받을 준비가 안 됐으면(NotImplemented) 기본 동작을 한다: X 는 숨기기, «종료» 는 끝내기
  auto result = std::make_unique<flutter::MethodResultFunctions<flutter::EncodableValue>>(
      nullptr, nullptr, [this, quit_if_missing]() {
        if (quit_if_missing) Quit(); else HideToTray();
      });
  channel_->InvokeMethod(method, nullptr, std::move(result));
}

void FlutterWindow::Quit() {
  if (quitting_) return;
  quitting_ = true;
  quit_asked_ = true;
  PostMessageW(GetHandle(), kQuitNow, 0, 0);
}

void FlutterWindow::FinishQuit() {
  KillTimer(GetHandle(), kQuitTimer);
  SaveIfVisible();
  RemoveTrayIcon();
  DestroyWindow(GetHandle());  // WM_DESTROY → PostQuitMessage(SetQuitOnClose)
}

LRESULT
FlutterWindow::MessageHandler(HWND hwnd, UINT const message,
                              WPARAM const wparam,
                              LPARAM const lparam) noexcept {
  // Give Flutter, including plugins, an opportunity to handle window messages.
  if (flutter_controller_) {
    std::optional<LRESULT> result =
        flutter_controller_->HandleTopLevelWindowProc(hwnd, message, wparam,
                                                      lparam);
    if (result) {
      return *result;
    }
  }

  if (show_message_ != 0 && message == show_message_) {  // 같은 앱을 한 번 더 실행했다
    if (!quit_asked_) ShowFromTray();  // 끝내는 중이면 다시 띄우지 않는다(11/13 최종 검토)
    return 0;
  }
  if (taskbar_created_ != 0 && message == taskbar_created_) {
    // 탐색기가 다시 켜졌거나 화면 배율이 바뀌었다. 아이콘이 남아 있을 수 있으므로 지우고 다시 단다
    Shell_NotifyIconW(NIM_DELETE, &tray_);
    tray_added_ = false;
    AddTrayIcon();
    return 0;
  }

  switch (message) {
    case WM_FONTCHANGE:
      flutter_controller_->engine()->ReloadSystemFonts();
      break;
    case WM_CLOSE:
      if (!quitting_) AskDart("closeRequested", false);
      return 0;  // 끝내는 중이면 FinishQuit 이 창 위치를 저장하고 닫는다
    case kQuitNow:
      FinishQuit();
      return 0;
    case WM_TIMER:
      if (wparam == kQuitTimer) {
        Quit();
        return 0;
      }
      break;
    case WM_ENDSESSION:
      if (wparam) {
        SaveIfVisible();
        RemoveTrayIcon();
      }
      break;
    case kTrayMessage:
      switch (LOWORD(lparam)) {
        case NIN_SELECT:
        case NIN_KEYSELECT:
        case WM_LBUTTONDBLCLK:
          ShowFromTray();
          return 0;
        case WM_CONTEXTMENU:
          ShowTrayMenu(GET_X_LPARAM(wparam), GET_Y_LPARAM(wparam));
          return 0;
      }
      return 0;
  }

  return Win32Window::MessageHandler(hwnd, message, wparam, lparam);
}
