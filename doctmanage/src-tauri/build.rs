fn main() {
    tauri_build::try_build(
        tauri_build::Attributes::new().app_manifest(
            // ⚠️ 这里列出的命令才会生成 allow-<命令> 权限，capabilities/default.json 才能授权。
            // 前端是从 http://127.0.0.1:51780（远程源）加载的，未列出的命令调用会被 ACL 拒绝，
            // 表现为"点了没反应"（Promise 静默失败）——open_external 就曾因此漏掉，
            // 导致桌面端点备案号/外链打不开浏览器。新增 #[tauri::command] 时务必同步这里 + capabilities。
            tauri_build::AppManifest::new().commands(&[
                "app_version",
                "set_title_bar_color",
                "set_auto_launch",
                "get_auto_launch",
                "quit_app",
                "is_uninstall_mode",
                "uninstall_app",
                "check_update",
                "open_external",
                "download_update",
                "pause_update",
                "cancel_update",
            ]),
        ),
    )
    .expect("failed to run tauri-build");
}
