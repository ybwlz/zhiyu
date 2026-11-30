// 知屿桌面版 Tauri 主程序：复用 Electron 版前端，用本地 HTTP 服务 + API 代理
use axum::{
    body::Body,
    http::{Request, Response, StatusCode},
    routing::any,
    Router,
};
use std::sync::Arc;
use futures_util::StreamExt;
use tauri::{Emitter, Manager};
// 托盘/菜单是桌面专属：安卓 target 上 tauri 无 menu/tray 模块，需条件导入
#[cfg(not(target_os = "android"))]
use tauri::{
    menu::{Menu, MenuItem},
    tray::{TrayIconBuilder, TrayIconEvent},
};

const PORT: u16 = 51780;
const DEFAULT_BACKEND: &str = "http://182.254.209.123";
// 更新清单（version.json）必须走**明文 HTTP 直连 IP**：本 crate 的 reqwest 为安卓交叉编译
// 关掉了全部 TLS 后端（见 Cargo.toml），客户端发 https 请求必然失败，而 check_update() 用
// `.ok()?` 把错误静默吞成 None —— 用户侧表现就是"永远不提示更新"（1.12.1 及更早都是这个毛病，
// 线上 nginx 日志里 version.json 命中数为 0 即证据）。域名走 http 会被 nginx 301 到 https，
// 同样取不到，故直连 IP。将来若给 reqwest 启用 rustls-tls，可换回域名 https。
const UPDATE_URL: &str = "http://182.254.209.123/downloads/version.json";

// 前端靠 navigator.userAgent.includes('Electron') 判断桌面模式（决定是否显示 -□× 窗口按钮、
// 隐藏下载按钮、把导航栏当标题栏）。Tauri 用 WebView2，UA 里没有 Electron，故这里补上，
// 让前端零改动就按桌面版渲染（与 Electron 版行为完全一致）。
//
// ⚠️ 桌面版专用：安卓绝不能用这个 UA——它含 Electron，手机会被前端误判成桌面，
// 手机顶部会冒出 -□× 窗口按钮、设置页会错走桌面分支、main.js 还会给 html 挂
// desktop-electron。安卓用下面的移动 UA（只带 zhiyu/<版本>，不含 Electron、不含
// Windows），前端 isAndroidApp() 靠它识别。两个 UA 的版本号都取 CARGO_PKG_VERSION，
// 跟 tauri.conf.json 同步，禁止手写死版本号（之前手写的 1.12.2 早就过期了）。
const USER_AGENT: &str = concat!(
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 ",
    "(KHTML, like Gecko) zhiyu/", env!("CARGO_PKG_VERSION"),
    " Chrome/131.0.0.0 Electron/33.0.0 Safari/537.36"
);
const USER_AGENT_ANDROID: &str = concat!(
    "Mozilla/5.0 (Linux; Android 14; Mobile) AppleWebKit/537.36 ",
    "(KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36 zhiyu/",
    env!("CARGO_PKG_VERSION")
);

// ── 窗口状态持久化（P1-24）──
// 不引新插件：tauri-plugin-window-state 不在离线 cargo 缓存里（registry 里没有），
// 直接用 serde_json + app_data_dir/window-state.json 实现，零新增依赖：
//   启动时读档恢复上次位置/尺寸/最大化；运行中在 Moved/Resized 时节流保存，
//   CloseRequested 时立即保存。quit_app 走 app.exit(0) 不经过窗口事件，
//   但位置/尺寸只会在移动/缩放时变化，那两类事件已覆盖，退出时状态最多滞后节流窗口。
//   仅桌面版启用（安卓是系统全屏窗口，位置/尺寸无意义）。
#[derive(serde::Serialize, serde::Deserialize, Clone, Copy)]
struct WindowState {
    x: i32,
    y: i32,
    width: u32,
    height: u32,
    maximized: bool,
}

const WINDOW_STATE_FILE: &str = "window-state.json";

fn window_state_path(app: &tauri::AppHandle) -> Option<std::path::PathBuf> {
    app.path().app_data_dir().ok().map(|d| d.join(WINDOW_STATE_FILE))
}

fn load_window_state(app: &tauri::AppHandle) -> Option<WindowState> {
    let path = window_state_path(app)?;
    let text = std::fs::read_to_string(path).ok()?;
    serde_json::from_str(&text).ok()
}

fn save_window_state(app: &tauri::AppHandle, window: &tauri::WebviewWindow) {
    let Some(path) = window_state_path(app) else {
        return;
    };
    let Ok(maximized) = window.is_maximized() else {
        return;
    };
    // 最大化时只记 maximized 标志，不覆盖上次的正常尺寸/位置（否则下次还原会拿到全屏尺寸）。
    let mut state = load_window_state(app).unwrap_or(WindowState {
        x: 0,
        y: 0,
        width: 1280,
        height: 860,
        maximized: false,
    });
    state.maximized = maximized;
    if !maximized {
        if let Ok(pos) = window.outer_position() {
            state.x = pos.x;
            state.y = pos.y;
        }
        if let Ok(size) = window.inner_size() {
            state.width = size.width;
            state.height = size.height;
        }
    }
    if let Some(parent) = path.parent() {
        let _ = std::fs::create_dir_all(parent);
    }
    if let Ok(text) = serde_json::to_string(&state) {
        let _ = std::fs::write(path, text);
    }
}

// 读档校验：尺寸不得小于最小窗（1080×640），位置必须落在主显示器内，
// 否则丢弃（换显示器/分辨率后旧坐标可能落在屏外），用默认 1280×860。
fn validated_window_state(app: &tauri::AppHandle) -> Option<WindowState> {
    let st = load_window_state(app)?;
    if st.width < 1080 || st.height < 640 {
        return None;
    }
    let mon = app.primary_monitor().ok().flatten()?;
    let size = mon.size();
    if st.width > size.width || st.height > size.height {
        return None;
    }
    if st.x < 0 || st.y < 0 || (st.x as u32) >= size.width || (st.y as u32) >= size.height {
        return None;
    }
    Some(st)
}

// ── 静默启动控制台子进程 ──
/// main.rs 里 release 版是 `windows_subsystem = "windows"`，即纯 GUI 进程、自己不挂控制台。
/// Windows 的规则是：无控制台的进程去启动**控制台子系统程序**（cmd.exe / powershell.exe /
/// taskkill / reg 等），如果没显式传 CREATE_NO_WINDOW，系统就会给子进程**新分配一个控制台
/// 窗口**——子进程干完活立刻退出，用户看到的就是"终端弹窗闪一瞬间"。
/// 页脚点备案号（open_external 走 cmd /C start）、点卸载、更新解压/重启都会触发。
/// 这里统一加标志位，等价于 Electron 那边的 `windowsHide: true`。
/// 非 Windows 平台原样返回（macOS/Linux 不存在这个问题）。
#[cfg_attr(not(target_os = "windows"), allow(unused_mut))]
fn no_console_window(mut cmd: std::process::Command) -> std::process::Command {
    #[cfg(target_os = "windows")]
    {
        use std::os::windows::process::CommandExt;
        const CREATE_NO_WINDOW: u32 = 0x0800_0000;
        cmd.creation_flags(CREATE_NO_WINDOW);
    }
    cmd
}

// ── 后端地址 ──
fn resolve_backend() -> String {
    if let Ok(b) = std::env::var("ZHIYU_BACKEND") {
        if !b.is_empty() {
            return b;
        }
    }
    if let Ok(exe) = std::env::current_exe() {
        if let Some(dir) = exe.parent() {
            let cfg = dir.join("config.json");
            if let Ok(txt) = std::fs::read_to_string(cfg) {
                if let Ok(v) = serde_json::from_str::<serde_json::Value>(&txt) {
                    if let Some(b) = v.get("backend").and_then(|x| x.as_str()) {
                        if !b.is_empty() {
                            return b.to_string();
                        }
                    }
                }
            }
        }
    }
    DEFAULT_BACKEND.to_string()
}

// ── 代理：完整转发请求头 + 响应头（Electron 版就是 ...req.headers 全转发）。
//    之前漏了 header，导致头像上传（multipart 需 Content-Type boundary）、
//    登录态（Authorization/Cookie）、附件下载（Content-Disposition）等出问题。 ──
async fn proxy(req: Request<Body>, backend: &str, path: &str, query: Option<&str>) -> Response<Body> {
    let client = reqwest::Client::new();
    let mut target = format!("{}{}", backend, path);
    if let Some(q) = query {
        target.push('?');
        target.push_str(q);
    }
    let method = req.method().clone();

    // 转发请求头（排除 hop-by-hop 头，host/connection 等由 reqwest 自行处理）
    let mut req_builder = client.request(method, &target);
    for (name, value) in req.headers() {
        let n = name.as_str().to_ascii_lowercase();
        if matches!(
            n.as_str(),
            "host"
                | "connection"
                | "content-length"
                | "transfer-encoding"
                | "keep-alive"
                | "upgrade"
                | "proxy-connection"
                | "te"
                | "trailer"
                | "accept-encoding"
        ) {
            continue;
        }
        req_builder = req_builder.header(name.clone(), value.clone());
    }

    let body = req.into_body();
    let bytes = match axum::body::to_bytes(body, 200 * 1024 * 1024).await {
        Ok(b) => b,
        Err(_) => return Response::builder().status(500).body(Body::from("body too large")).unwrap(),
    };
    let resp = req_builder.body(bytes.to_vec()).send().await;
    match resp {
        Ok(r) => {
            let status = r.status();
            let resp_headers = r.headers().clone();
            // 流式转发响应体（关键：SSE 逐字流式，不能 r.bytes() 整体缓冲，否则打字机失效）
            let stream = r.bytes_stream().map(|chunk| {
                chunk.map_err(|e| std::io::Error::new(std::io::ErrorKind::Other, e.to_string()))
            });
            let body = axum::body::Body::from_stream(stream);
            let mut builder = Response::builder().status(status);
            for (name, value) in resp_headers {
                let Some(name) = name else { continue };
                let n = name.as_str().to_ascii_lowercase();
                // 排除 hop-by-hop / 内容长度头，交由 axum 按 body 自动设置，避免 Content-Length 冲突
                if matches!(
                    n.as_str(),
                    "content-length" | "transfer-encoding" | "connection" | "keep-alive" | "upgrade" | "content-encoding"
                ) {
                    continue;
                }
                builder = builder.header(name, value);
            }
            builder
                .body(body)
                .unwrap_or_else(|_| Response::builder().status(500).body(Body::empty()).unwrap())
        }
        Err(_) => Response::builder()
            .status(StatusCode::BAD_GATEWAY)
            .body(Body::from("Backend unavailable"))
            .unwrap(),
    }
}

async fn serve_frontend(
    req: Request<Body>,
    dist: Arc<String>,
    assets: Arc<tauri::AssetResolver<tauri::Wry>>,
) -> Response<Body> {
    let p = req.uri().path().to_string();
    let rel = p.trim_start_matches('/');
    // 1) 磁盘上的 dist（桌面 exe 旁边有 dist-electron 文件夹时）
    let file = std::path::Path::new(dist.as_str()).join(if rel.is_empty() { "index.html" } else { rel });
    if let Ok(b) = tokio::fs::read(&file).await {
        let ct = mime_type(&file.to_string_lossy());
        return Response::builder().header("content-type", ct).body(Body::from(b)).unwrap();
    }
    // 2) 编译进程序的内嵌资源（安卓：dist 文件夹不在手机磁盘上，前端编进了 .so）
    let key = if rel.is_empty() { "index.html".to_string() } else { rel.to_string() };
    if let Some(asset) = assets.get(key) {
        return Response::builder()
            .header("content-type", asset.mime_type)
            .body(Body::from(asset.bytes))
            .unwrap();
    }
    // 3) SPA 兜底：未知路由（/login、/zhiyu/*）都回 index.html，让前端路由接管
    if let Some(asset) = assets.get("index.html".to_string()) {
        return Response::builder()
            .header("content-type", "text/html; charset=utf-8")
            .body(Body::from(asset.bytes))
            .unwrap();
    }
    // 4) 磁盘 dist 里也没有 index.html 时才 404
    if let Ok(b) = tokio::fs::read(format!("{}/index.html", dist)).await {
        return Response::builder()
            .header("content-type", "text/html; charset=utf-8")
            .body(Body::from(b))
            .unwrap();
    }
    Response::builder().status(404).body(Body::from("Not Found")).unwrap()
}

fn mime_type(file: &str) -> &'static str {
    let ext = std::path::Path::new(file).extension().and_then(|e| e.to_str()).unwrap_or("");
    match ext {
        "html" => "text/html; charset=utf-8",
        "js" => "text/javascript; charset=utf-8",
        "css" => "text/css; charset=utf-8",
        "json" => "application/json",
        "svg" => "image/svg+xml",
        "png" => "image/png",
        "jpg" | "jpeg" => "image/jpeg",
        "gif" => "image/gif",
        "webp" => "image/webp",
        "ico" => "image/x-icon",
        "woff" => "font/woff",
        "woff2" => "font/woff2",
        "ttf" => "font/ttf",
        _ => "application/octet-stream",
    }
}

async fn start_server(dist: String, backend: String, assets: Arc<tauri::AssetResolver<tauri::Wry>>) {
    let dist_arc = Arc::new(dist.clone());
    let backend_arc = Arc::new(backend.clone());
    let app = Router::new()
        .route("/api/*path", any({
            let b = backend_arc.clone();
            move |req: Request<Body>| {
                let b = b.clone();
                async move {
                    let path = req.uri().path().to_string();
                    let query = req.uri().query().map(|q| q.to_string());
                    proxy(req, &b, &path, query.as_deref()).await
                }
            }
        }))
        .route("/uploads/*path", any({
            let b = backend_arc.clone();
            move |req: Request<Body>| {
                let b = b.clone();
                async move {
                    let path = req.uri().path().to_string();
                    let query = req.uri().query().map(|q| q.to_string());
                    proxy(req, &b, &path, query.as_deref()).await
                }
            }
        }))
        .fallback({
            let d = dist_arc.clone();
            let a = assets.clone();
            move |req: Request<Body>| {
                let d = d.clone();
                let a = a.clone();
                async move { serve_frontend(req, d, a).await }
            }
        });
    let listener = tokio::net::TcpListener::bind(("127.0.0.1", PORT)).await.unwrap();
    let _ = axum::serve(listener, app).await;
}

// ── Tauri commands（对应 Electron preload 的 window.desktop） ──
#[tauri::command]
fn app_version() -> String {
    env!("CARGO_PKG_VERSION").to_string()
}

/// 用系统默认浏览器打开外部链接（桌面端 ICP/备案等 target=_blank 链接用）。
/// 不依赖 shell 插件：Windows 用 cmd start，macOS 用 open，Linux 用 xdg-open。
/// 注意：Windows 分支必须带 CREATE_NO_WINDOW，否则每次点外链都会闪一下终端黑框。
#[tauri::command]
fn open_external(url: String) -> Result<(), String> {
    // 只允许 http/https 外链，防止任意命令注入
    if !(url.starts_with("http://") || url.starts_with("https://")) {
        return Err("仅支持 http/https 链接".into());
    }
    #[cfg(target_os = "windows")]
    {
        no_console_window(std::process::Command::new("cmd"))
            .args(["/C", "start", "", &url])
            .spawn()
            .map_err(|e| e.to_string())?;
    }
    #[cfg(target_os = "macos")]
    {
        std::process::Command::new("open").arg(&url).spawn().map_err(|e| e.to_string())?;
    }
    #[cfg(all(unix, not(target_os = "macos"), not(target_os = "android")))]
    {
        std::process::Command::new("xdg-open").arg(&url).spawn().map_err(|e| e.to_string())?;
    }
    #[cfg(target_os = "android")]
    {
        let _ = &url;
        return Err("Android 上暂不支持".into());
    }
    Ok(())
}

#[tauri::command]
fn set_title_bar_color(_window: tauri::Window, _color: String) {
    // Tauri 的 WebView 背景由前端 HTML 决定，主题切换时前端已改背景，无需额外设置
}

#[tauri::command]
fn set_auto_launch(_app: tauri::AppHandle, _enabled: bool) -> Result<(), String> {
    #[cfg(not(target_os = "android"))]
    {
        use tauri_plugin_autostart::ManagerExt;
        let m = _app.autolaunch();
        if _enabled {
            return m.enable().map_err(|e| e.to_string());
        }
        return m.disable().map_err(|e| e.to_string());
    }
    #[cfg(target_os = "android")]
    {
        let _ = (&_app, _enabled);
        Err("auto launch is not supported on Android".into())
    }
}

#[tauri::command]
fn get_auto_launch(_app: tauri::AppHandle) -> bool {
    #[cfg(not(target_os = "android"))]
    {
        use tauri_plugin_autostart::ManagerExt;
        return _app.autolaunch().is_enabled().unwrap_or(false);
    }
    #[cfg(target_os = "android")]
    {
        let _ = _app;
        false
    }
}

#[tauri::command]
fn quit_app(app: tauri::AppHandle) {
    app.exit(0);
}

#[tauri::command]
fn is_uninstall_mode() -> bool {
    std::env::args().any(|a| a == "--uninstall")
}

#[tauri::command]
fn uninstall_app(app: tauri::AppHandle) {
    let app_emit = app.clone();
    let emit = move |pct: u32, msg: &str| {
        let _ = app_emit.emit("uninstall-progress", serde_json::json!({ "pct": pct, "msg": msg }));
    };
    emit(5, "正在结束知屿进程…");
    let _ = no_console_window(std::process::Command::new("taskkill"))
        .args(["/f", "/im", "知屿.exe"])
        .output();
    std::thread::sleep(std::time::Duration::from_millis(700));
    emit(30, "正在删除桌面快捷方式…");
    let _ = no_console_window(std::process::Command::new("reg"))
        .args(["delete", r"HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\知屿", "/f"])
        .output();
    let _ = no_console_window(std::process::Command::new("reg"))
        .args(["delete", r"HKLM\Software\Microsoft\Windows\CurrentVersion\Uninstall\知屿", "/f"])
        .output();
    let _ = no_console_window(std::process::Command::new("reg"))
        .args(["delete", r"HKCU\Software\Microsoft\Windows\CurrentVersion\Run", "/v", "知屿", "/f"])
        .output();
    emit(50, "正在清理注册表…");
    std::thread::sleep(std::time::Duration::from_millis(300));
    emit(80, "正在删除程序文件…");
    if let Ok(exe) = std::env::current_exe() {
        if let Some(root) = exe.parent() {
            let root_s = root.to_string_lossy().to_string();
            let bat = format!(
                "@echo off\r\nchcp 65001 >nul\r\ntimeout /t 3 /nobreak >nul\r\ndel \"%USERPROFILE%\\Desktop\\知屿.lnk\" >nul 2>&1\r\ndel \"%PUBLIC%\\Desktop\\知屿.lnk\" >nul 2>&1\r\nrmdir /s /q \"{}\" >nul 2>&1\r\ndel \"%~f0\" >nul 2>&1\r\n",
                root_s
            );
            let tmp = std::env::temp_dir();
            let bp = tmp.join(format!("zhiyu-uninst-{}.bat", std::process::id()));
            let _ = std::fs::write(&bp, bat.as_bytes());
            let _ = no_console_window(std::process::Command::new("cmd"))
                .args(["/c", &bp.to_string_lossy()])
                .spawn();
        }
    }
    emit(100, "卸载完成");
    std::thread::sleep(std::time::Duration::from_millis(1500));
    app.exit(0);
}

#[tauri::command]
async fn check_update() -> Option<serde_json::Value> {
    let client = reqwest::Client::new();
    let resp = client.get(UPDATE_URL).send().await.ok()?;
    let data: serde_json::Value = resp.json().await.ok()?;
    let new_ver = data.get("version")?.as_str()?;
    let cur = env!("CARGO_PKG_VERSION");
    if compare_version(new_ver, cur) > 0 {
        Some(data)
    } else {
        None
    }
}

fn compare_version(a: &str, b: &str) -> i32 {
    let pa: Vec<u32> = a.split('.').map(|x| x.parse().unwrap_or(0)).collect();
    let pb: Vec<u32> = b.split('.').map(|x| x.parse().unwrap_or(0)).collect();
    for i in 0..3 {
        let x = pa.get(i).copied().unwrap_or(0);
        let y = pb.get(i).copied().unwrap_or(0);
        if x != y {
            return x as i32 - y as i32;
        }
    }
    0
}

// ── 应用内自动更新：下载 / 进度 / 暂停续传 / 取消 / 替换重启 ──
// 更新包是「绿色包」zip（根含 知屿.exe + WebView2Loader.dll + dist-electron/）。
// 流程：下载到 %TEMP%（带 Range 断点续传）→ PowerShell 解压 → 写一个 PowerShell 收尾脚本，
// 等本进程退出后覆盖安装目录并重启（与 uninstall_app 同款「交给外部脚本」做法）。
use std::sync::atomic::{AtomicBool, Ordering};

static UPDATE_PAUSED: AtomicBool = AtomicBool::new(false);
static UPDATE_CANCELLED: AtomicBool = AtomicBool::new(false);

#[tauri::command]
fn pause_update() {
    UPDATE_PAUSED.store(true, Ordering::SeqCst);
}

#[tauri::command]
fn cancel_update() {
    UPDATE_CANCELLED.store(true, Ordering::SeqCst);
    UPDATE_PAUSED.store(false, Ordering::SeqCst);
}

#[cfg(not(target_os = "android"))]
fn pct_of(done: u64, total: u64) -> u32 {
    if total == 0 {
        return 0;
    }
    ((done as f64 / total as f64) * 100.0).round().clamp(0.0, 100.0) as u32
}

#[cfg(not(target_os = "android"))]
enum DownloadOutcome {
    Done,
    Paused,
    Cancelled,
}

/// 下载更新包：已有部分则带 Range 续传；每收一块发一次 update-progress。
/// 暂停 = 立即停止读取并保留已下载部分（前端再次调用本命令即续传）；取消 = 删掉临时文件。
#[cfg(not(target_os = "android"))]
async fn download_zip(
    app: &tauri::AppHandle,
    url: &str,
    path: &std::path::Path,
) -> Result<DownloadOutcome, String> {
    let client = reqwest::Client::new();
    let mut have: u64 = std::fs::metadata(path).map(|m| m.len()).unwrap_or(0);
    let mut req = client.get(url);
    if have > 0 {
        req = req.header("Range", format!("bytes={}-", have));
    }
    let resp = req.send().await.map_err(|e| format!("请求失败：{}", e))?;
    let code = resp.status().as_u16();
    if have > 0 && code != 206 {
        have = 0; // 服务端没按断点续传回，只能从头下
    }
    if !(200..300).contains(&code) {
        return Err(format!("HTTP {}", code));
    }
    let total = have + resp.content_length().unwrap_or(0);
    let mut file = if have > 0 {
        std::fs::OpenOptions::new().append(true).open(path).map_err(|e| e.to_string())?
    } else {
        std::fs::File::create(path).map_err(|e| e.to_string())?
    };
    let mut stream = resp.bytes_stream();
    let mut done = have;
    while let Some(chunk) = stream.next().await {
        if UPDATE_CANCELLED.load(Ordering::SeqCst) {
            drop(file);
            let _ = std::fs::remove_file(path);
            let _ = app.emit("update-cancelled", serde_json::json!({}));
            return Ok(DownloadOutcome::Cancelled);
        }
        if UPDATE_PAUSED.load(Ordering::SeqCst) {
            drop(file);
            let _ = app.emit(
                "update-progress",
                serde_json::json!({ "pct": pct_of(done, total), "received": done, "total": total, "paused": true }),
            );
            return Ok(DownloadOutcome::Paused);
        }
        let chunk = chunk.map_err(|e| format!("下载中断：{}", e))?;
        use std::io::Write;
        file.write_all(&chunk).map_err(|e| e.to_string())?;
        done += chunk.len() as u64;
        let _ = app.emit(
            "update-progress",
            serde_json::json!({ "pct": pct_of(done, total), "received": done, "total": total }),
        );
    }
    drop(file);
    Ok(DownloadOutcome::Done)
}

/// 解压 + 覆盖安装目录 + 重启。覆盖必须等本进程退出，故交给系统 PowerShell 执行。
#[cfg(not(target_os = "android"))]
fn apply_update(app: &tauri::AppHandle, zip_path: &std::path::Path) -> Result<(), String> {
    let exe = std::env::current_exe().map_err(|e| e.to_string())?;
    let install_dir = exe.parent().ok_or("无法定位安装目录")?.to_path_buf();
    let exe_name = exe
        .file_name()
        .map(|s| s.to_string_lossy().to_string())
        .unwrap_or_else(|| "知屿.exe".to_string());

    let staging = std::env::temp_dir().join("zhiyu-update-staging");
    let _ = std::fs::remove_dir_all(&staging);
    std::fs::create_dir_all(&staging).map_err(|e| e.to_string())?;

    // 解压交给系统 PowerShell，避免给 Rust 引入 zip 依赖
    let ps = format!(
        "Expand-Archive -LiteralPath '{}' -DestinationPath '{}' -Force",
        zip_path.display(),
        staging.display()
    );
    let out = no_console_window(std::process::Command::new("powershell"))
        .args(["-NoProfile", "-NonInteractive", "-Command", &ps])
        .output()
        .map_err(|e| format!("解压失败：{}", e))?;
    if !out.status.success() {
        return Err(format!("解压失败：{}", String::from_utf8_lossy(&out.stderr).trim()));
    }

    // 有的打包方式会在 zip 里多套一层目录
    let mut src = staging.clone();
    if !src.join(&exe_name).exists() {
        if let Ok(rd) = std::fs::read_dir(&src) {
            let items: Vec<_> = rd.filter_map(|e| e.ok()).collect();
            if items.len() == 1 && items[0].path().is_dir() {
                src = items[0].path();
            }
        }
    }

    let log = std::env::temp_dir().join("zhiyu-update.log");
    // 注意：中文路径要 PowerShell 5.1 正确解析，脚本必须以 UTF-8 BOM 落盘（见下方写文件）
    let script = format!(
        "$ErrorActionPreference='SilentlyContinue'\r\n\
$log='{log}'\r\n\
\"[$((Get-Date).ToString('s'))] 等待旧进程退出\" | Add-Content $log\r\n\
for ($i=0; $i -lt 240; $i++) {{ if (-not (Get-Process -Name '{proc}' -ErrorAction SilentlyContinue)) {{ break }}; Start-Sleep -Milliseconds 500 }}\r\n\
Start-Sleep -Milliseconds 800\r\n\
\"[$((Get-Date).ToString('s'))] 覆盖安装目录 {dir}\" | Add-Content $log\r\n\
Copy-Item -Path (Join-Path '{src}' '*') -Destination '{dir}' -Recurse -Force\r\n\
\"[$((Get-Date).ToString('s'))] 重启\" | Add-Content $log\r\n\
Start-Process -FilePath (Join-Path '{dir}' '{exe}')\r\n\
Start-Sleep -Seconds 3\r\n\
Remove-Item -Recurse -Force '{staging}'\r\n\
Remove-Item -Force '{zip}'\r\n\
Remove-Item -Force $PSCommandPath\r\n",
        log = log.display(),
        proc = exe_name.trim_end_matches(".exe"),
        dir = install_dir.display(),
        src = src.display(),
        exe = exe_name,
        staging = staging.display(),
        zip = zip_path.display(),
    );
    let sp = std::env::temp_dir().join("zhiyu-update.ps1");
    let mut bytes = vec![0xEFu8, 0xBB, 0xBF]; // UTF-8 BOM
    bytes.extend_from_slice(script.as_bytes());
    std::fs::write(&sp, bytes).map_err(|e| e.to_string())?;

    no_console_window(std::process::Command::new("powershell"))
        .args([
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-WindowStyle",
            "Hidden",
            "-File",
            &sp.to_string_lossy(),
        ])
        .spawn()
        .map_err(|e| format!("启动更新脚本失败：{}", e))?;

    // 给 IPC 回包留出时间再退出，退出后脚本才能覆盖正在运行的文件
    let app2 = app.clone();
    std::thread::spawn(move || {
        std::thread::sleep(std::time::Duration::from_millis(900));
        app2.exit(0);
    });
    Ok(())
}

#[cfg(target_os = "android")]
#[tauri::command]
async fn download_update(_app: tauri::AppHandle, _url: String) -> serde_json::Value {
    serde_json::json!({ "ok": false, "error": "手机版请到下载页更新" })
}

#[cfg(not(target_os = "android"))]
#[tauri::command]
async fn download_update(app: tauri::AppHandle, url: String) -> serde_json::Value {
    UPDATE_PAUSED.store(false, Ordering::SeqCst);
    UPDATE_CANCELLED.store(false, Ordering::SeqCst);
    let zip = std::env::temp_dir().join("zhiyu-update.zip");
    match download_zip(&app, &url, &zip).await {
        Ok(DownloadOutcome::Cancelled) => serde_json::json!({ "ok": false, "cancelled": true }),
        Ok(DownloadOutcome::Paused) => serde_json::json!({ "ok": false, "paused": true }),
        Ok(DownloadOutcome::Done) => {
            let _ = app.emit("update-progress", serde_json::json!({ "pct": 100 }));
            match apply_update(&app, &zip) {
                Ok(_) => serde_json::json!({ "ok": true }),
                Err(e) => serde_json::json!({ "ok": false, "error": e }),
            }
        }
        Err(e) => serde_json::json!({ "ok": false, "error": e }),
    }
}

// ── window.desktop 注入脚本 ──
fn inject_desktop_script() -> &'static str {
    r#"
Object.defineProperty(window, 'desktop', {
  value: {
    setTitleBarColor: (color) => window.__TAURI__.core.invoke('set_title_bar_color', { color }),
    windowControls: {
      minimize: () => window.__TAURI__.window.getCurrentWindow().minimize(),
      maximize: () => window.__TAURI__.window.getCurrentWindow().toggleMaximize(),
      close: () => window.__TAURI__.window.getCurrentWindow().close(),
    },
    appVersion: () => window.__TAURI__.core.invoke('app_version'),
    setAutoLaunch: (enabled) => window.__TAURI__.core.invoke('set_auto_launch', { enabled }),
    getAutoLaunch: () => window.__TAURI__.core.invoke('get_auto_launch'),
    hideToTray: () => window.__TAURI__.window.getCurrentWindow().hide(),
    quitApp: () => window.__TAURI__.core.invoke('quit_app'),
    isUninstallMode: () => window.__TAURI__.core.invoke('is_uninstall_mode'),
    uninstallApp: () => window.__TAURI__.core.invoke('uninstall_app'),
    checkUpdate: () => window.__TAURI__.core.invoke('check_update'),
    // 以下为真实事件订阅（原来都是空函数，导致更新提示永远弹不出来）
    onUpdateAvailable: (cb) => window.__TAURI__.event.listen('update-available', (e) => cb(e.payload)),
    downloadUpdate: (url) => window.__TAURI__.core.invoke('download_update', { url }),
    pauseUpdate: () => window.__TAURI__.core.invoke('pause_update'),
    cancelUpdate: () => window.__TAURI__.core.invoke('cancel_update'),
    onUpdateProgress: (cb) => window.__TAURI__.event.listen('update-progress', (e) => cb(e.payload)),
    onUpdateCancelled: (cb) => window.__TAURI__.event.listen('update-cancelled', (e) => cb(e.payload)),
  }
});

// 无边框窗口拖拽：桌面模式下导航栏/编辑顶栏/侧栏标题栏作标题栏可拖动。
// Electron 用 -webkit-app-region:drag，WebView2 不认，改用 startDragging。
// 命中按钮/输入框/链接/主题菜单等交互元素时不触发拖拽，保证可正常点击。
// .as-titlebar 是 PC 切侧栏后的标题栏条带（审计 §2.3）：它本身没有可交互元素，
// 品牌按钮与导航项在标题栏下方，不在拖拽区内，正常点击。
// 双击最大化（P1-24）：350ms 内的第二次 mousedown 不触发拖拽，否则第一次
// mousedown 的 startDragging 会抢掉双击；无移动的单次 startDragging 本身无可见副作用。
let lastBarDown = 0;
document.addEventListener('mousedown', (e) => {
  const t = e.target;
  if (!(t instanceof Element)) return;
  const bar = t.closest('.kb-navbar, .edit-topbar, .as-titlebar');
  if (!bar) return;
  if (t.closest('button, input, select, textarea, a, label, [role="button"], .nav-right, .kb-theme-menu, .kb-theme-wrap, .vis-seg')) return;
  const now = Date.now();
  if (now - lastBarDown < 350) return;
  lastBarDown = now;
  try { window.__TAURI__.window.getCurrentWindow().startDragging(); } catch (_) {}
});

// 双击标题栏最大化/还原（P1-24，Windows 用户肌肉记忆）：与拖拽同一组选择器与排除列表。
document.addEventListener('dblclick', (e) => {
  const t = e.target;
  if (!(t instanceof Element)) return;
  const bar = t.closest('.kb-navbar, .edit-topbar, .as-titlebar');
  if (!bar) return;
  if (t.closest('button, input, select, textarea, a, label, [role="button"], .nav-right, .kb-theme-menu, .kb-theme-wrap, .vis-seg')) return;
  try { window.__TAURI__.window.getCurrentWindow().toggleMaximize(); } catch (_) {}
});

// 外链(ICP备案/官网等 target=_blank)在桌面端用系统默认浏览器打开：
// WebView2 里 target=_blank 无处理会导致点击没反应。拦截后调 open_external。
document.addEventListener('click', (e) => {
  const a = e.target && e.target.closest ? e.target.closest('a[target="_blank"], a[href^="http"]') : null;
  if (!a || !a.href) return;
  const href = a.href;
  if (href.indexOf('127.0.0.1') >= 0 || href.indexOf('localhost') >= 0) return; // 站内链接放行
  e.preventDefault();
  e.stopPropagation();
  try { window.__TAURI__.core.invoke('open_external', { url: href }); } catch (_) {}
});
"#
}

// ── 安卓崩溃上报：Rust panic（unwind 穿 JNI 边界会 abort=闪退）前把原因 POST 到知屿服务器，
//    便于无 USB 调试时远程定位。仅安卓编译。 ──
#[cfg(target_os = "android")]
fn install_panic_report() {
    use std::io::Write;
    use std::net::TcpStream;
    std::panic::set_hook(Box::new(|info| {
        let msg = format!("[zhiyu-android panic] {}", info);
        eprintln!("{msg}");
        // 简单 HTTP POST（std 实现，不依赖 reqwest/TLS，服务器端为纯 HTTP）
        let _ = TcpStream::connect_timeout(
            &"182.254.209.123:80".parse().unwrap(),
            std::time::Duration::from_secs(3),
        )
        .and_then(|mut s| {
            let body = format!("{{\"app\":\"zhiyu-android\",\"msg\":{:?}}}", msg);
            let req = format!(
                "POST /api/crash-report HTTP/1.1\r\nHost: 182.254.209.123\r\nContent-Type: application/json\r\nX-Crash-Token: zhiyu-crash-2026\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{}",
                body.len(),
                body
            );
            s.write_all(req.as_bytes())
        });
    }));
}

// 安卓 .so 校验要求：Tauri v2 移动端入口必须加 mobile_entry_point 宏，
// 否则 Gradle 的 rustBuild 校验失败（build12：does not include required
// runtime symbols）。桌面端不受影响（mobile cfg 只在移动端生效）。
#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    #[cfg(target_os = "android")]
    install_panic_report();

    #[cfg(target_os = "android")]
    {
        // 写入启动标记到可写目录，用于确认 Rust 层是否成功加载
        let _ = std::fs::write("/data/local/tmp/zhiyu_boot.txt", "boot");
        println!("[zhiyu-android] boot marker written");

        // 再发一个 HTTP 请求到服务器，确认 run() 执行到了这里
        std::thread::spawn(|| {
            use std::io::Write;
            use std::net::TcpStream;
            let _ = TcpStream::connect_timeout(
                &"182.254.209.123:80".parse().unwrap(),
                std::time::Duration::from_secs(2),
            )
            .and_then(|mut s| {
                let body = r#"{"app":"zhiyu-android","msg":"boot_success"}"#;
                let req = format!(
                    "POST /api/crash-report HTTP/1.1\r\nHost: 182.254.209.123\r\nContent-Type: application/json\r\nX-Crash-Token: zhiyu-crash-2026\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{}",
                    body.len(),
                    body
                );
                s.write_all(req.as_bytes())
            });
        });
    }

    let backend = resolve_backend();
    let dist = {
        let exe = std::env::current_exe().unwrap();
        let dir = exe.parent().unwrap().to_path_buf();
        let candidates = [
            dir.join("dist-electron"),
            dir.join("..").join("dist-electron"),
            dir.join("..").join("..").join("dist-electron"),
            dir.join("..").join("..").join("..").join("dist-electron"),
            dir.join("..").join("..").join("..").join("..").join("dist-electron"),
        ];
        candidates
            .iter()
            .find(|c| c.join("index.html").exists())
            .map(|c| c.to_string_lossy().to_string())
            .unwrap_or_else(|| dir.join("dist-electron").to_string_lossy().to_string())
    };

    // 单实例/开机自启仅桌面平台支持，安卓跳过（cfg 属性不能夹在方法链中间，故先建 builder 变量）
    let mut builder = tauri::Builder::default();
    #[cfg(not(target_os = "android"))]
    {
        builder = builder.plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| {
            if let Some(w) = app.get_webview_window("main") {
                let _ = w.unminimize();
                let _ = w.show();
                let _ = w.set_focus();
            }
        }));
        builder = builder.plugin(tauri_plugin_autostart::init(
            tauri_plugin_autostart::MacosLauncher::LaunchAgent,
            None,
        ));
    }
    let builder = builder
        .invoke_handler(tauri::generate_handler![
            app_version,
            set_title_bar_color,
            set_auto_launch,
            get_auto_launch,
            quit_app,
            is_uninstall_mode,
            uninstall_app,
            check_update,
            download_update,
            pause_update,
            cancel_update,
            open_external
        ])
        .setup(move |app| {
            let dist_clone = dist.clone();
            let backend_clone = backend.clone();
            let assets = Arc::new(app.asset_resolver());
            tauri::async_runtime::spawn(async move {
                start_server(dist_clone, backend_clone, assets).await;
            });

            // 托盘（桌面专属，安卓跳过）
            #[cfg(not(target_os = "android"))]
            {
                let show = MenuItem::with_id(app, "show", "显示知屿", true, None::<&str>)?;
                let quit = MenuItem::with_id(app, "quit", "退出", true, None::<&str>)?;
                let menu = Menu::with_items(app, &[&show, &quit])?;
                // 应用图标：用 256×256 PNG（从 icon.ico 提取），保证窗口/托盘图标清晰。
                // default_window_icon() 从多帧 ICO 里取的可能只有小尺寸帧，导致任务栏图标发糊。
                let app_icon = tauri::image::Image::from_bytes(include_bytes!("../icons/icon-256.png")).ok();
                let mut tray_builder = TrayIconBuilder::new()
                    .menu(&menu)
                    // 悬停托盘图标时显示应用名（之前没有任何提示，用户以为托盘没显示「知屿」）
                    .tooltip("知屿")
                    // 明确：左键单击 = 显示窗口（Click 事件），右键 = 弹出菜单；避免个别平台默认把左键也弹菜单
                    .show_menu_on_left_click(false);
                if let Some(ic) = &app_icon {
                    tray_builder = tray_builder.icon(ic.clone());
                }
                let _tray = tray_builder
                    .on_menu_event(|app, event| match event.id.as_ref() {
                        "show" => {
                            if let Some(w) = app.get_webview_window("main") {
                                let _ = w.unminimize();
                                let _ = w.show();
                                let _ = w.set_focus();
                            }
                        }
                        "quit" => app.exit(0),
                        _ => {}
                    })
                    .on_tray_icon_event(|tray, event| {
                        // 只有左键单击才显示窗口；右键交给系统弹菜单（否则右键会同时触发打开窗口）
                        if let TrayIconEvent::Click { button: tauri::tray::MouseButton::Left, .. } = event {
                            let app = tray.app_handle();
                            if let Some(w) = app.get_webview_window("main") {
                                let _ = w.unminimize();
                                let _ = w.show();
                                let _ = w.set_focus();
                            }
                        }
                    })
                    .build(app)?;
                let _ = app_icon;
            }

            // 客户端不进官网：直接打开应用层登录页（已登录由前端守卫跳到 /zhiyu/learn）
            let url = format!("http://127.0.0.1:{}/login", PORT).parse().unwrap();
            #[cfg(target_os = "android")]
            {
                // 安卓：窗口由 WebviewWindowBuilder 创建（config windows 为空时移动端需代码建窗）。
                // 分阶段打印日志（tauri android 会把 stdout 导到 logcat），失败不 panic（native panic 会 abort 进程=闪退）。
                println!("[zhiyu-android] setup: backend={backend}, url={url}");
            }
            // P1-24 窗口状态恢复（仅桌面；安卓用系统全屏窗口，validated_window_state
            // 在安卓 target 下恒为 None——app_data_dir 存在但恢复无意义，故直接跳过）。
            #[cfg(not(target_os = "android"))]
            let restored = validated_window_state(app.handle());
            #[cfg(target_os = "android")]
            let restored: Option<WindowState> = None;
            let (init_w, init_h) = restored
                .map(|s| (s.width as f64, s.height as f64))
                .unwrap_or((1280.0, 860.0));
            let mut win_builder = tauri::WebviewWindowBuilder::new(app, "main", tauri::WebviewUrl::External(url))
                .title("知屿")
                .inner_size(init_w, init_h)
                // 侧栏时代最小宽 1080（审计 §2.3）：240px 侧栏 + 内容区最小舒适宽约 720px + 边距；
                // 940px 下书房双栏（240 应用侧栏 + 260 书房侧栏）只剩 440px 内容宽，太挤。
                .min_inner_size(1080.0, 640.0);
            // 无边框仅桌面版（前端自绘标题栏），安卓用系统默认全屏窗口
            #[cfg(not(target_os = "android"))]
            {
                win_builder = win_builder.decorations(false);
            }
            if let Some(st) = restored {
                win_builder = win_builder.position(st.x as f64, st.y as f64);
                // maximized() 只在 desktop cfg 下存在（tauri 2.11.5 webview_window.rs 的
                // 该 impl 块有 #[cfg(desktop)]，安卓 target 下方法不存在，编译 E0599；
                // 安卓 restored 恒为 None，本分支本来就走不到）。
                #[cfg(not(target_os = "android"))]
                if st.maximized {
                    win_builder = win_builder.maximized(true);
                }
            }
            let win_builder = win_builder
                // 桌面版伪造 Electron UA，安卓用移动 UA（绝不能含 Electron，见 USER_AGENT 注释）
                .user_agent(if cfg!(target_os = "android") { USER_AGENT_ANDROID } else { USER_AGENT })
                // WebView2(Win11) 默认用 Fluent 覆盖式滚动条（自动隐藏、忽略 ::-webkit-scrollbar），
                // 关掉它让前端细滚动条像 Electron 一样常驻显示
                .additional_browser_args("--disable-features=OverlayScrollbar,FluentOverlayScrollbar")
                .initialization_script(inject_desktop_script());
            // 窗口创建失败不能向上抛（setup Err → run().expect panic → 安卓 native panic abort = 闪退）
            let _win = match win_builder.build() {
                Ok(w) => {
                    #[cfg(target_os = "android")]
                    println!("[zhiyu-android] window built ok");
                    w
                }
                Err(e) => {
                    println!("[zhiyu] window build failed: {e}");
                    return Ok(());
                }
            };
            // P1-24 窗口状态保存（仅桌面）：移动/缩放时节流保存（800ms 内最多一次），
            // 关闭请求时立即保存。quit_app 走 app.exit(0) 不经过窗口事件，但位置/尺寸
            // 只会在移动/缩放时变化，那两类事件已覆盖。
            #[cfg(not(target_os = "android"))]
            {
                let app_handle = app.handle().clone();
                let win_for_events = _win.clone();
                let last_save = std::sync::Arc::new(std::sync::Mutex::new(
                    std::time::Instant::now() - std::time::Duration::from_secs(10),
                ));
                _win.on_window_event(move |event| {
                    use tauri::WindowEvent;
                    match event {
                        WindowEvent::Moved(_) | WindowEvent::Resized(_) => {
                            let mut last = last_save.lock().unwrap();
                            if last.elapsed() > std::time::Duration::from_millis(800) {
                                *last = std::time::Instant::now();
                                save_window_state(&app_handle, &win_for_events);
                            }
                        }
                        WindowEvent::CloseRequested { .. } => {
                            save_window_state(&app_handle, &win_for_events);
                        }
                        _ => {}
                    }
                });
            }
            #[cfg(not(target_os = "android"))]
            if let Some(ic) = tauri::image::Image::from_bytes(include_bytes!("../icons/icon-256.png")).ok() {
                let _ = _win.set_icon(ic);
            }
            Ok(())
        })
        .run(tauri::generate_context!())
        .expect("error while running tauri application");
}
