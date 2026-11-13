#ifndef RUNNER_FLUTTER_WINDOW_H_
#define RUNNER_FLUTTER_WINDOW_H_

#include <flutter/dart_project.h>
#include <flutter/encodable_value.h>
#include <flutter/flutter_view_controller.h>
#include <flutter/method_channel.h>
#include <shellapi.h>

#include <memory>
#include <string>

#include "win32_window.h"

// A window that does nothing but host a Flutter view.
// 11/13: 창을 닫으면 알림 영역(트레이)에 남는다. X 버튼 · 메뉴 «종료» 는 Dart(ExitFlow)가 정하고,
// 채널 ai_agency/window 로 hide · quit · notify 를 돌려준다.
class FlutterWindow : public Win32Window {
 public:
  // Creates a new FlutterWindow hosting a Flutter view running |project|.
  // |key| 는 실행 파일마다 다른 이름(window_state.h InstanceKey)이다.
  FlutterWindow(const flutter::DartProject& project, const std::wstring& key);
  virtual ~FlutterWindow();

  // 지난번 창 크기 · 위치를 되살린다. 첫 화면이 그려지기 전에 부른다
  void RestorePlacement();

 protected:
  // Win32Window:
  bool OnCreate() override;
  void OnDestroy() override;
  LRESULT MessageHandler(HWND window, UINT const message, WPARAM const wparam,
                         LPARAM const lparam) noexcept override;

 private:
  void AddTrayIcon();
  void RemoveTrayIcon();
  void ShowTrayMenu(int x, int y);
  void ShowFromTray();
  void HideToTray();
  void Notify(const std::wstring& title, const std::wstring& body);
  void AskDart(const std::string& method, bool quit_if_missing);
  void Quit();
  void FinishQuit();
  void SaveIfVisible();

  // The project to run.
  flutter::DartProject project_;

  // The Flutter instance hosted by this window.
  std::unique_ptr<flutter::FlutterViewController> flutter_controller_;

  std::unique_ptr<flutter::MethodChannel<flutter::EncodableValue>> channel_;
  std::wstring key_;
  NOTIFYICONDATAW tray_{};
  bool tray_added_ = false;
  bool quitting_ = false;
  bool quit_asked_ = false;  // 메뉴 «종료» 를 눌렀거나 끝내는 중
  bool start_maximized_ = false;
  UINT show_message_ = 0;
  UINT taskbar_created_ = 0;
};

#endif  // RUNNER_FLUTTER_WINDOW_H_
