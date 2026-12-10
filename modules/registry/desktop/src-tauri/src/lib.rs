use tauri::image::Image;
use tauri::menu::{Menu, MenuItem};
use tauri::tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent};
use std::sync::atomic::{AtomicU64, Ordering};
use std::time::{Duration, SystemTime, UNIX_EPOCH};
use tauri::{
    ActivationPolicy, AppHandle, Manager, RunEvent, WebviewUrl, WebviewWindowBuilder, WindowEvent,
};

mod daemon_client;
#[cfg(test)]
mod rows;
#[cfg(target_os = "macos")]
mod tray_arm;

/// Two click deliveries (the status button and the tray event) arrive for one
/// physical click. A second one inside this window is the same click.
const SAME_CLICK: u64 = 300;
const DESTROY_POLL_INTERVAL: Duration = Duration::from_millis(25);
const DESTROY_MAX_ATTEMPTS: usize = 40;

static LAST_OPEN_MS: AtomicU64 = AtomicU64::new(0);

fn now_ms() -> u64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_millis() as u64)
        .unwrap_or(0)
}

fn same_click(previous_ms: u64, now_ms: u64) -> bool {
    now_ms.saturating_sub(previous_ms) < SAME_CLICK
}

fn accept_open() -> bool {
    let now = now_ms();
    let previous = LAST_OPEN_MS.load(Ordering::SeqCst);
    if same_click(previous, now) {
        return false;
    }
    LAST_OPEN_MS.store(now, Ordering::SeqCst);
    true
}

/// Open or focus the board. One physical click is handled once.
fn open_app(app: &AppHandle) {
    if !accept_open() {
        return;
    }
    let app = app.clone();
    tauri::async_runtime::spawn(async move {
        let _ = open_board(app).await;
    });
}

/// The board is served by the daemon; the window loads that origin only.
fn board_url(port: u16) -> String {
    format!("http://127.0.0.1:{port}/")
}

/// Whether any window managed by the app is currently visible.
pub fn has_visible_window(app: &AppHandle) -> bool {
    app.webview_windows()
        .values()
        .any(|window| window.is_visible().unwrap_or(false))
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum DesiredPolicy {
    Accessory,
    Regular,
}

impl DesiredPolicy {
    #[cfg(target_os = "macos")]
    fn into_tauri(self) -> ActivationPolicy {
        match self {
            Self::Accessory => ActivationPolicy::Accessory,
            Self::Regular => ActivationPolicy::Regular,
        }
    }
}

fn policy_for_visibility(has_visible_windows: bool) -> DesiredPolicy {
    if has_visible_windows {
        DesiredPolicy::Regular
    } else {
        DesiredPolicy::Accessory
    }
}

#[cfg(target_os = "macos")]
fn sync_activation_policy(app: &AppHandle) {
    let visible = has_visible_window(app);
    let policy = policy_for_visibility(visible).into_tauri();
    tray_arm::apply_activation_policy(&policy);
    let _ = app.set_activation_policy(policy);
    if visible {
        tray_arm::set_dock_icon();
    }
}

/// Read macOS's current activation policy for this process (main thread only).
#[cfg(target_os = "macos")]
pub fn current_activation_policy() -> Option<&'static str> {
    use objc2_app_kit::NSApplicationActivationPolicy;
    Some(match tray_arm::current_activation_policy()? {
        NSApplicationActivationPolicy::Regular => "Regular",
        NSApplicationActivationPolicy::Accessory => "Accessory",
        NSApplicationActivationPolicy::Prohibited => "Prohibited",
        _ => "Unknown",
    })
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum BoardShowAction {
    CreateNew,
    FocusExisting,
    DestroyLeftover,
}

fn board_show_action(has_existing: bool, existing_visible: bool) -> BoardShowAction {
    if !has_existing {
        BoardShowAction::CreateNew
    } else if existing_visible {
        BoardShowAction::FocusExisting
    } else {
        BoardShowAction::DestroyLeftover
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum BoardShowState {
    Visible,
    DestroyingLeftover,
}

/// Ensure the daemon is up, open (or focus) the board, and sync the Dock policy.
/// Returns the board URL.
///
/// Daemon I/O stays off the UI thread; AppKit / window work must run on main
/// (otherwise macOS traps with "Must only be used from the main thread").
async fn open_board(app: AppHandle) -> Result<String, String> {
    let port = tauri::async_runtime::spawn_blocking(|| daemon_client::ensure_daemon(None))
        .await
        .map_err(|e| e.to_string())??;
    open_board_at(app, board_url(port)).await
}

/// Open (or focus) the board at `url`, waiting for any lingering non-visible
/// board window to finish destroying before rebuilding `"board"`.
pub async fn open_board_at(app: AppHandle, url: String) -> Result<String, String> {
    for attempt in 0..DESTROY_MAX_ATTEMPTS {
        let (tx, rx) = std::sync::mpsc::channel();
        let app_ui = app.clone();
        let url_ui = url.clone();
        app.run_on_main_thread(move || {
            let _ = tx.send(show_or_create_board(&app_ui, &url_ui));
        })
        .map_err(|e| e.to_string())?;

        match rx.recv().map_err(|e| e.to_string())?? {
            BoardShowState::Visible => return Ok(url),
            BoardShowState::DestroyingLeftover => {
                if attempt + 1 == DESTROY_MAX_ATTEMPTS {
                    return Err(
                        "timed out waiting for closed board window to finish destroying".into(),
                    );
                }
                let _ = tauri::async_runtime::spawn_blocking(|| {
                    std::thread::sleep(DESTROY_POLL_INTERVAL);
                })
                .await;
            }
        }
    }
    Err("failed to open board window".into())
}

/// AppKit / Tauri window work — call only from the main thread.
fn show_or_create_board(app: &AppHandle, url: &str) -> Result<BoardShowState, String> {
    if let Some(board) = app.get_webview_window("board") {
        // A closed board can linger in the manager. Reusing it leaves the
        // webview stuck on Loading; destroy and build a fresh one instead.
        let visible = board.is_visible().unwrap_or(false);
        return match board_show_action(true, visible) {
            BoardShowAction::FocusExisting => {
                board.set_focus().map_err(|e| e.to_string())?;
                #[cfg(target_os = "macos")]
                tray_arm::order_front(&board);
                #[cfg(target_os = "macos")]
                sync_activation_policy(app);
                Ok(BoardShowState::Visible)
            }
            BoardShowAction::DestroyLeftover => {
                let _ = board.destroy();
                #[cfg(target_os = "macos")]
                sync_activation_policy(app);
                Ok(BoardShowState::DestroyingLeftover)
            }
            BoardShowAction::CreateNew => unreachable!(),
        };
    }

    let external = url.parse::<tauri::Url>().map_err(|e| e.to_string())?;
    let board = match WebviewWindowBuilder::new(app, "board", WebviewUrl::External(external))
        .title("Agent Registry")
        .inner_size(1100.0, 800.0)
        .build()
    {
        Ok(board) => board,
        Err(err) => {
            #[cfg(target_os = "macos")]
            sync_activation_policy(app);
            return Err(err.to_string());
        }
    };

    if let Err(err) = board.show() {
        let _ = board.destroy();
        #[cfg(target_os = "macos")]
        sync_activation_policy(app);
        return Err(err.to_string());
    }

    #[cfg(target_os = "macos")]
    sync_activation_policy(app);
    let _ = board.set_focus();
    #[cfg(target_os = "macos")]
    tray_arm::order_front(&board);
    Ok(BoardShowState::Visible)
}

/// An exit request with no code is Tauri noticing the last window closed. The
/// tray must outlive its windows; an explicit exit (Quit) carries a code.
fn keeps_tray_alive(code: Option<i32>) -> bool {
    code.is_none()
}

/// The login item is named after the menu's own Tauri identifier, so its
/// LaunchAgent is `com.tjdsneto.agent-registry.menu` and never the daemon's.
fn autostart_plugin() -> tauri::plugin::TauriPlugin<tauri::Wry> {
    let builder = tauri_plugin_autostart::Builder::new().app_name("com.tjdsneto.agent-registry.menu");
    #[cfg(target_os = "macos")]
    let builder = builder.macos_launcher(tauri_plugin_autostart::MacosLauncher::LaunchAgent);
    builder.build()
}

/// Keep the menu-bar app in Accessory mode whenever no visible window remains,
/// and keep the tray alive when the last window closes.
pub fn handle_run_event(app: &AppHandle, event: RunEvent) {
    match event {
        RunEvent::Ready => {
            #[cfg(target_os = "macos")]
            sync_activation_policy(app);
        }
        RunEvent::WindowEvent {
            event: WindowEvent::Destroyed,
            ..
        } => {
            #[cfg(target_os = "macos")]
            sync_activation_policy(app);
        }
        #[cfg(target_os = "macos")]
        RunEvent::Reopen {
            has_visible_windows,
            ..
        } => {
            if !has_visible_windows {
                sync_activation_policy(app);
            }
        }
        RunEvent::ExitRequested { code, api, .. } => {
            if keeps_tray_alive(code) {
                api.prevent_exit();
                #[cfg(target_os = "macos")]
                sync_activation_policy(app);
            }
        }
        _ => {}
    }
}

/// Build the menu-bar app. Tests pass `enable_autostart = false` so they never
/// modify the host's LaunchAgents.
pub fn build_app(enable_autostart: bool) -> tauri::App {
    let mut builder = tauri::Builder::default();
    if enable_autostart {
        builder = builder.plugin(autostart_plugin());
    }
    builder
        .setup(move |app| {
            #[cfg(target_os = "macos")]
            app.set_activation_policy(ActivationPolicy::Accessory);

            // Start the menu bar at login. This registers only the menu app's own
            // login item; it never touches the daemon's LaunchAgent.
            if enable_autostart {
                use tauri_plugin_autostart::ManagerExt;
                let autostart = app.autolaunch();
                if !autostart.is_enabled().unwrap_or(false) {
                    let _ = autostart.enable();
                }
            }

            let quit = MenuItem::with_id(app, "quit", "Quit", true, None::<&str>)?;
            let menu = Menu::with_items(app, &[&quit])?;
            let icon = Image::from_bytes(include_bytes!("../icons/tray.png"))?;
            let tray = TrayIconBuilder::with_id("registry")
                .icon(icon)
                .icon_as_template(false)
                .tooltip("Agent Registry")
                .menu(&menu)
                .show_menu_on_left_click(false)
                .on_menu_event(|app, event| {
                    if event.id().as_ref() == "quit" {
                        app.exit(0);
                    }
                })
                .on_tray_icon_event(move |tray, event| {
                    if let TrayIconEvent::Click {
                        button: MouseButton::Left,
                        button_state: MouseButtonState::Up,
                        ..
                    } = event
                    {
                        open_app(tray.app_handle());
                    }
                })
                .build(app)?;
            // The status item's click catcher does not receive the click, so the
            // button itself is wired to open the board. See tray_arm.
            #[cfg(target_os = "macos")]
            tray_arm::install(&tray);
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("agent-registry menu")
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    build_app(true).run(handle_run_event);
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn board_url_is_the_daemon_origin() {
        assert_eq!(board_url(7777), "http://127.0.0.1:7777/");
    }

    #[test]
    fn only_a_codeless_exit_request_is_kept_alive() {
        assert!(keeps_tray_alive(None));
        assert!(!keeps_tray_alive(Some(0)));
    }

    #[test]
    fn a_second_delivery_of_the_same_click_is_ignored() {
        assert!(same_click(1_000, 1_200));
        assert!(!same_click(1_000, 1_300));
    }

    #[test]
    fn dock_policy_requires_a_visible_window() {
        assert_eq!(policy_for_visibility(false), DesiredPolicy::Accessory);
        assert_eq!(policy_for_visibility(true), DesiredPolicy::Regular);
    }

    #[test]
    fn board_show_action_destroys_non_visible_leftover() {
        assert_eq!(board_show_action(false, false), BoardShowAction::CreateNew);
        assert_eq!(
            board_show_action(true, true),
            BoardShowAction::FocusExisting
        );
        assert_eq!(
            board_show_action(true, false),
            BoardShowAction::DestroyLeftover
        );
    }
}
