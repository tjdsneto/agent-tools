#[cfg(not(target_os = "macos"))]
fn main() {}

#[cfg(target_os = "macos")]
fn main() {
    macos::run();
}

#[cfg(target_os = "macos")]
mod macos {
    use std::io::{Read, Write};
    use std::net::TcpListener;
    use std::process::Command;
    use std::sync::atomic::{AtomicBool, Ordering};
    use std::sync::Arc;
    use std::time::{Duration, Instant};

    use agent_registry_menu::{
        build_app, current_activation_policy, handle_run_event, has_visible_window, open_board_at,
    };
    use tauri::{AppHandle, Manager, RunEvent};

    fn in_aqua_session() -> bool {
        if std::env::var_os("AGENT_REGISTRY_SKIP_GUI_SMOKE").is_some() {
            return false;
        }
        Command::new("launchctl")
            .arg("managername")
            .output()
            .map(|o| String::from_utf8_lossy(&o.stdout).trim() == "Aqua")
            .unwrap_or(false)
    }

    fn spawn_stub_board_server() -> String {
        let listener = TcpListener::bind("127.0.0.1:0").expect("bind stub server");
        let port = listener.local_addr().expect("stub local addr").port();
        std::thread::spawn(move || {
            for stream in listener.incoming().flatten() {
                let mut stream = stream;
                let mut buf = [0u8; 1024];
                let _ = stream.read(&mut buf);
                let body = "<!doctype html><html><body>ok</body></html>";
                let resp = format!(
                    "HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{}",
                    body.len(),
                    body
                );
                let _ = stream.write_all(resp.as_bytes());
            }
        });
        format!("http://127.0.0.1:{port}/")
    }

    fn main_policy_and_visible(app: &AppHandle) -> (Option<&'static str>, bool, bool) {
        let (tx, rx) = std::sync::mpsc::channel();
        let handle = app.clone();
        app.run_on_main_thread(move || {
            let policy = current_activation_policy();
            let visible = has_visible_window(&handle);
            let board_exists = handle.get_webview_window("board").is_some();
            let _ = tx.send((policy, visible, board_exists));
        })
        .expect("dispatch main thread check");
        rx.recv().expect("recv main thread check")
    }

    fn lsappinfo_type(pid: u32) -> Option<String> {
        let out = Command::new("lsappinfo")
            .args(["info", "-only", "ApplicationType", &pid.to_string()])
            .output()
            .ok()?;
        let text = String::from_utf8_lossy(&out.stdout);
        for line in text.lines() {
            if let Some(rest) = line.split("type=\"").nth(1) {
                if let Some(val) = rest.split('"').next() {
                    return Some(val.to_string());
                }
            }
        }
        None
    }

    fn wait_until(
        timeout: Duration,
        label: &str,
        mut pred: impl FnMut() -> Result<(), String>,
    ) -> Result<(), String> {
        let deadline = Instant::now() + timeout;
        let mut last_err = String::new();
        while Instant::now() < deadline {
            match pred() {
                Ok(()) => return Ok(()),
                Err(e) => {
                    last_err = e;
                    std::thread::sleep(Duration::from_millis(50));
                }
            }
        }
        Err(format!("{label}: timed out ({last_err})"))
    }

    fn run_smoke_sequence(app: AppHandle, url: String) -> Result<(), String> {
        let pid = std::process::id();
        let timeout = Duration::from_secs(5);

        // 1. Launch with no board open -> Accessory / UIElement + tray present.
        if app.tray_by_id("registry").is_none() {
            return Err("tray icon 'registry' missing at launch".into());
        }
        wait_until(timeout, "launch accessory", || {
            let (policy, visible, board_exists) = main_policy_and_visible(&app);
            if visible || board_exists {
                return Err(format!("expected no board at launch (visible={visible}, exists={board_exists})"));
            }
            if policy != Some("Accessory") {
                return Err(format!("expected Accessory at launch, got {policy:?}"));
            }
            let ls = lsappinfo_type(pid);
            if ls.as_deref() != Some("UIElement") {
                return Err(format!("expected lsappinfo UIElement at launch, got {ls:?}"));
            }
            Ok(())
        })?;

        // 2. Open board -> Regular / Foreground.
        tauri::async_runtime::block_on(open_board_at(app.clone(), url.clone()))?;
        wait_until(timeout, "open regular", || {
            let (policy, visible, _) = main_policy_and_visible(&app);
            if !visible {
                return Err("expected board visible after open".into());
            }
            if policy != Some("Regular") {
                return Err(format!("expected Regular while board open, got {policy:?}"));
            }
            let ls = lsappinfo_type(pid);
            if ls.as_deref() != Some("Foreground") {
                return Err(format!("expected lsappinfo Foreground while open, got {ls:?}"));
            }
            Ok(())
        })?;

        // 3. Close via CloseRequested (board.close()) -> Accessory / UIElement + tray stays.
        {
            let handle = app.clone();
            app.run_on_main_thread(move || {
                if let Some(board) = handle.get_webview_window("board") {
                    let _ = board.close();
                }
            })
            .map_err(|e| e.to_string())?;
        }
        wait_until(timeout, "close_requested restores accessory", || {
            let (policy, visible, exists) = main_policy_and_visible(&app);
            if visible || exists {
                return Err(format!("expected board closed (visible={visible}, exists={exists})"));
            }
            if policy != Some("Accessory") {
                return Err(format!("expected Accessory after close, got {policy:?}"));
            }
            let ls = lsappinfo_type(pid);
            if ls.as_deref() != Some("UIElement") {
                return Err(format!("expected lsappinfo UIElement after close, got {ls:?}"));
            }
            Ok(())
        })?;
        if app.tray_by_id("registry").is_none() {
            return Err("tray icon disappeared after close".into());
        }

        // 4. Reopen, then close via board.destroy() (bypasses CloseRequested) -> Accessory.
        tauri::async_runtime::block_on(open_board_at(app.clone(), url.clone()))?;
        wait_until(timeout, "reopen regular", || {
            let (policy, visible, _) = main_policy_and_visible(&app);
            if !visible || policy != Some("Regular") {
                return Err(format!("expected Regular on reopen (visible={visible}, policy={policy:?})"));
            }
            Ok(())
        })?;
        {
            let handle = app.clone();
            app.run_on_main_thread(move || {
                if let Some(board) = handle.get_webview_window("board") {
                    let _ = board.destroy();
                }
            })
            .map_err(|e| e.to_string())?;
        }
        wait_until(timeout, "destroy restores accessory", || {
            let (policy, visible, exists) = main_policy_and_visible(&app);
            if visible || exists {
                return Err(format!("expected board destroyed (visible={visible}, exists={exists})"));
            }
            if policy != Some("Accessory") {
                return Err(format!("expected Accessory after destroy, got {policy:?}"));
            }
            let ls = lsappinfo_type(pid);
            if ls.as_deref() != Some("UIElement") {
                return Err(format!("expected lsappinfo UIElement after destroy, got {ls:?}"));
            }
            Ok(())
        })?;

        // 5. Reopen, hide (non-visible leftover board), then reopen -> destroys leftover, rebuilds, Regular -> close -> Accessory.
        tauri::async_runtime::block_on(open_board_at(app.clone(), url.clone()))?;
        {
            let handle = app.clone();
            app.run_on_main_thread(move || {
                if let Some(board) = handle.get_webview_window("board") {
                    let _ = board.hide();
                }
            })
            .map_err(|e| e.to_string())?;
        }
        wait_until(timeout, "board hidden", || {
            let (_, visible, exists) = main_policy_and_visible(&app);
            if !exists || visible {
                return Err(format!("expected hidden board (exists={exists}, visible={visible})"));
            }
            Ok(())
        })?;
        tauri::async_runtime::block_on(open_board_at(app.clone(), url))?;
        wait_until(timeout, "rebuilt after hidden leftover", || {
            let (policy, visible, _) = main_policy_and_visible(&app);
            if !visible || policy != Some("Regular") {
                return Err(format!("expected Regular after rebuild (visible={visible}, policy={policy:?})"));
            }
            Ok(())
        })?;
        {
            let handle = app.clone();
            app.run_on_main_thread(move || {
                if let Some(board) = handle.get_webview_window("board") {
                    let _ = board.close();
                }
            })
            .map_err(|e| e.to_string())?;
        }
        wait_until(timeout, "final close accessory", || {
            let (policy, visible, exists) = main_policy_and_visible(&app);
            if visible || exists || policy != Some("Accessory") {
                return Err(format!("expected Accessory at end (visible={visible}, exists={exists}, policy={policy:?})"));
            }
            let ls = lsappinfo_type(pid);
            if ls.as_deref() != Some("UIElement") {
                return Err(format!("expected lsappinfo UIElement at end, got {ls:?}"));
            }
            Ok(())
        })?;

        // 6. Invalid URL error must not flip to Regular.
        let bad = tauri::async_runtime::block_on(open_board_at(
            app.clone(),
            "://not-a-valid-url".to_string(),
        ));
        if bad.is_ok() {
            return Err("expected invalid URL to fail".into());
        }
        let (policy, visible, _) = main_policy_and_visible(&app);
        if visible || policy != Some("Accessory") {
            return Err(format!(
                "expected Accessory after failed open, got visible={visible}, policy={policy:?}"
            ));
        }

        Ok(())
    }

    pub fn run() {
        if !in_aqua_session() {
            eprintln!("skipping dock_policy_smoke: not in an Aqua GUI session");
            return;
        }
        eprintln!("[smoke] starting dock_policy_smoke in Aqua session");

        let url = spawn_stub_board_server();
        let started = Arc::new(AtomicBool::new(false));
        let finished = Arc::new(AtomicBool::new(false));

        let app = build_app(false);
        let started_flag = Arc::clone(&started);
        let finished_flag = Arc::clone(&finished);

        app.run(move |app_handle, event| {
            let is_ready = matches!(event, RunEvent::Ready);
            handle_run_event(app_handle, event);

            if is_ready && !started_flag.swap(true, Ordering::SeqCst) {
                eprintln!("[smoke] RunEvent::Ready received");
                let handle = app_handle.clone();
                let url = url.clone();
                let done = Arc::clone(&finished_flag);
                std::thread::spawn(move || {
                    let outcome = run_smoke_sequence(handle.clone(), url);
                    done.store(true, Ordering::SeqCst);
                    match outcome {
                        Ok(()) => {
                            eprintln!("dock_policy_smoke: ok");
                            handle.exit(0);
                        }
                        Err(err) => {
                            eprintln!("dock_policy_smoke failed: {err}");
                            std::process::exit(1);
                        }
                    }
                });
            }
        });

        if !finished.load(Ordering::SeqCst) {
            panic!("dock_policy_smoke exited before completing");
        }
    }
}
