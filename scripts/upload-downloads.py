# -*- coding: utf-8 -*-
# 上传下载页产物到服务器（分块续传：每块 8MB，服务器已有部分自动跳过）
#
# ⚠️ 源路径必须指向**当前线上在用的产物**，否则会把线上回退成旧版（2026-09-10 核对）：
#   - 桌面绿色包：installer-cs/zhiyu-green.zip（Tauri 版，约 25MB = 知屿.exe + WebView2Loader.dll + dist-electron/）
#     不要用 release/zhiyu-win32-x64.zip（152MB，Electron 时代旧包，2026-08-14）
#   - 安装器：installer-cpp/知屿安装器.exe（C++ 版，约 26.6MB）
#     不要用 installer/dist-single/知屿安装器.exe（201MB，Electron 自绘旧版）
#   - 手机版：release/知屿-android-debug-arm64.apk -> downloads/zhiyu-android-debug.apk
#
# 手机版 APK 构建见 OPS-交接文档 §7.5：cd doctmanage && npx tauri android build
import paramiko, os, time

# 项目根（本脚本在 documentplatform/scripts/ 下）
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def upload_resume(sftp, src, dst):
    local = os.path.getsize(src)
    try:
        remote = sftp.stat(dst).st_size
    except Exception:
        remote = 0
    if remote >= local:
        print(f"[跳过] {os.path.basename(src)} 已完整({local/1048576:.0f}MB)")
        return True
    print(f"[上传] {os.path.basename(src)} 本地 {local/1048576:.0f}MB，已传 {remote/1048576:.0f}MB，续传中...", flush=True)
    done = remote
    with open(src, 'rb') as f:
        f.seek(remote)
        mode = 'r+b' if remote > 0 else 'wb'  # 已有部分续写，否则新建
        with sftp.open(dst, mode) as rf:
            if remote > 0:
                rf.seek(remote)
            while True:
                chunk = f.read(8 * 1024 * 1024)
                if not chunk:
                    break
                rf.write(chunk)
                rf.flush()
                done += len(chunk)
                pct = done * 100 // local
                print(f"   {done/1048576:.0f}/{local/1048576:.0f} MB ({pct}%)", flush=True)
    sz = sftp.stat(dst).st_size
    ok = sz == local
    print(f"[完成] {os.path.basename(src)} {sz/1048576:.0f}MB {'✔ 大小匹配' if ok else f'✘ 不匹配({sz} != {local})'}", flush=True)
    return ok

c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect("182.254.209.123", username="root", password="ybwlz..0426", timeout=30)
c.get_transport().set_keepalive(30)
sftp = c.open_sftp()

files = [
    # 桌面版绿色包（Tauri）→ 下载页 & 桌面版自动更新 version.json 指向的 zip
    (os.path.join(ROOT, "doctmanage/installer-cs/zhiyu-green.zip"),
     "/www/wwwroot/zhiyu/downloads/zhiyu-win32-x64.zip"),
    # C++ 安装器（单文件）
    (os.path.join(ROOT, "doctmanage/installer-cpp/知屿安装器.exe"),
     "/www/wwwroot/zhiyu/downloads/知屿安装器.exe"),
    # 手机版 Android APK
    (os.path.join(ROOT, "doctmanage/release/知屿-android-debug-arm64.apk"),
     "/www/wwwroot/zhiyu/downloads/zhiyu-android-debug.apk"),
]
allok = True
for src, dst in files:
    if not os.path.exists(src):
        print("[缺失]", src)
        allok = False
        continue
    try:
        if not upload_resume(sftp, src, dst):
            allok = False
    except Exception as e:
        print("[中断]", os.path.basename(src), repr(e), "稍后重跑本脚本即可续传", flush=True)
        allok = False
        break
sftp.close()
print("==========")
print("全部完成 ✔" if allok else "部分未完成，重跑本脚本可断点续传")
c.close()
