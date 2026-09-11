# -*- coding: utf-8 -*-
# 上传下载页产物到服务器 + 生成应用内更新清单 version.json
#
# 用法：
#   python upload-downloads.py                    # 用空更新说明
#   python upload-downloads.py "本次更新说明…"     # 更新说明写进 version.json 的 notes
#
# ⚠️ 源路径必须指向**当前线上在用的产物**，否则会把线上回退成旧版（2026-09-10 核对）：
#   - 桌面绿色包：installer-cs/zhiyu-green.zip（Tauri 版，约 25MB = 知屿.exe + WebView2Loader.dll + dist-electron/）
#     由 scripts/pack-desktop.ps1 生成；不要用 release/zhiyu-win32-x64.zip（152MB，Electron 时代旧包）
#   - 安装器：installer-cpp/知屿安装器.exe（C++ 版，约 26.6MB）
#     不要用 installer/dist-single/知屿安装器.exe（201MB，Electron 自绘旧版）
#   - 手机版：release/知屿-android-debug-arm64.apk -> downloads/zhiyu-android-debug.apk
#     （构建见 OPS-交接文档 §7.5：cd doctmanage && npx tauri android build）
#
# 上传采用「先传 <目标>.<大小>-<mtime>.part，完整后改名」：
#   - 线上正式文件永远是完整的（不会出现半截包被客户端下走）
#   - 中断可续传；不同版本的 part 文件名不同，不会互相续传污染
#   （旧实现用「服务器文件 >= 本地就跳过」，新包比旧包小时会静默跳过 → 已修）
import paramiko, os, sys, json, re, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # documentplatform/
DL = "/www/wwwroot/zhiyu/downloads"
DESKTOP_ZIP = DL + "/zhiyu-win32-x64.zip"
VERSION_JSON = DL + "/version.json"
# 更新清单里的下载地址：与桌面端 UPDATE_URL 同理，必须走明文 HTTP 直连 IP ——
# 客户端 reqwest 没编 TLS（为安卓交叉编译关掉），https 下载必然失败；域名走 http 会被 301 到 https。
DOWNLOAD_URL = "http://182.254.209.123/downloads/zhiyu-win32-x64.zip"

CHUNK = 8 * 1024 * 1024


def current_version():
    """版本号以 src-tauri/Cargo.toml 为准（桌面端 app_version 与版本比对都用它）。"""
    p = os.path.join(ROOT, "doctmanage/src-tauri/Cargo.toml")
    m = re.search(r'(?m)^version\s*=\s*"([^"]+)"', open(p, encoding="utf-8").read())
    if not m:
        raise SystemExit("无法从 src-tauri/Cargo.toml 读取版本号")
    return m.group(1)


def upload_resume(sftp, src, dst):
    local = os.path.getsize(src)
    st = os.stat(src)
    part = "%s.%d-%d.part" % (dst, local, int(st.st_mtime))
    try:
        remote = sftp.stat(part).st_size
    except Exception:
        remote = 0
    if remote > local:          # 残留的异常 part，重来
        try:
            sftp.remove(part)
        except Exception:
            pass
        remote = 0
    if remote == local:
        print("[复用] %s 的 .part 已完整(%.0fMB)" % (os.path.basename(src), local / 1048576))
    else:
        print("[上传] %s 本地 %.0fMB，已传 %.0fMB，续传中..."
              % (os.path.basename(src), local / 1048576, remote / 1048576), flush=True)
        done = remote
        with open(src, "rb") as f:
            f.seek(remote)
            mode = "r+b" if remote > 0 else "wb"
            with sftp.open(part, mode) as rf:
                if remote > 0:
                    rf.seek(remote)
                while True:
                    chunk = f.read(CHUNK)
                    if not chunk:
                        break
                    rf.write(chunk)
                    rf.flush()
                    done += len(chunk)
                    print("   %.0f/%.0f MB (%d%%)" % (done / 1048576, local / 1048576, done * 100 // local), flush=True)
    sz = sftp.stat(part).st_size
    if sz != local:
        print("[失败] %s 大小不匹配(%d != %d)" % (os.path.basename(src), sz, local))
        return False
    # 完整后才改名覆盖正式文件：优先用 OpenSSH 的原子 rename
    try:
        sftp.posix_rename(part, dst)
    except Exception:
        try:
            sftp.remove(dst)
        except Exception:
            pass
        sftp.rename(part, dst)
    print("[完成] %s -> %s  %.0fMB ✔" % (os.path.basename(src), dst, local / 1048576))
    return True


c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect("182.254.209.123", username="root", password="ybwlz..0426", timeout=30)
c.get_transport().set_keepalive(30)
sftp = c.open_sftp()

files = [
    # 桌面版绿色包（Tauri）→ 下载页 & 应用内更新 version.json 指向的 zip
    (os.path.join(ROOT, "doctmanage/installer-cs/zhiyu-green.zip"), DESKTOP_ZIP),
    # C++ 安装器（单文件）
    (os.path.join(ROOT, "doctmanage/installer-cpp/知屿安装器.exe"), DL + "/知屿安装器.exe"),
    # 手机版 Android APK
    (os.path.join(ROOT, "doctmanage/release/知屿-android-debug-arm64.apk"), DL + "/zhiyu-android-debug.apk"),
]

allok = True
zipok = False
for src, dst in files:
    if not os.path.exists(src):
        print("[缺失]", src)
        allok = False
        continue
    try:
        ok = upload_resume(sftp, src, dst)
        allok = allok and ok
        if dst == DESKTOP_ZIP and ok:
            zipok = True
    except Exception as e:
        print("[中断]", os.path.basename(src), repr(e), "稍后重跑本脚本即可续传", flush=True)
        allok = False
        break

# 只有桌面包确实传上去了，才更新 version.json：
# 否则会出现「清单说新版本、实际 zip 还是旧版」→ 客户端反复提示更新却装不上
if zipok:
    ver = current_version()
    manifest = {
        "version": ver,
        "notes": sys.argv[1] if len(sys.argv) > 1 else "",
        "url": DOWNLOAD_URL,
        "date": time.strftime("%Y-%m-%d"),
    }
    body = json.dumps(manifest, ensure_ascii=False).encode("utf-8")
    with sftp.open(VERSION_JSON, "wb") as f:
        f.write(body)
    print("[version.json] " + json.dumps(manifest, ensure_ascii=False))
else:
    print("[跳过] 桌面包未成功上传，version.json 保持原样（避免指向不存在的更新包）")
    allok = False

sftp.close()
print("==========")
print("全部完成 ✔" if allok else "部分未完成，重跑本脚本可断点续传")
c.close()
