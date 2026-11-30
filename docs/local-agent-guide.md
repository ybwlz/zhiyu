# 知屿本地 Agent 交接文档

给 yao 电脑上的桌面 agent（dsh / workbuddy 等）看的。目标：从 GitHub 拉取最新代码，在本地预览、构建、部署到生产服务器，全程走国内网络。

## 0. 仓库与分支

- GitHub：`ybwlz/zhiyu`，分支 `main`（唯一开发分支，直接在 main 上开发和提交）。
- 本地目录建议：`~/zhiyu`（或任意目录，下文以此为例）。
- 首次同步：moss 会给一个 git bundle 文件（带全部历史），在本地执行：
  `git clone zhiyu-main.bundle zhiyu && cd zhiyu && git remote add origin git@github.com:ybwlz/zhiyu.git`
  之后每次同步：`git pull origin main`（moss 每批会给一个新的增量 bundle 或直接推到 GitHub；能直接推时优先直接拉取）。
- 推送到 GitHub：用本机已有的 SSH key（GitHub 账号里已有 Windows PC 的 key），`git push origin main`。

## 1. 本地开发预览（给 yao 看改动，不用部署）

前端 `doctmanage/`（Vue 3 + Vite），后端 `backend/`（Flask），数据库 MariaDB/MySQL（库名 `document`）。

```bash
# 后端（需先建库、配好 backend/.env，见 backend/.env.example；本地开发不要用生产库）
cd backend && python -m venv venv && venv\Scripts\activate
pip install -r requirements.txt
python app.py            # 跑在 5000 端口

# 前端（另开一个终端）
cd doctmanage && npm install && npm run dev    # 跑在 5173 端口
```

浏览器打开 `http://localhost:5173` 就是开发版，改完前端代码自动热更新，yao 直接在自己浏览器里看，不用隧道。
测试账号（仅本地开发库）：testmoss / Test123456。

## 2. 网页版部署（推到 zhiyur.cn）

服务器：上海腾讯云，`root@100.87.117.119`（内网）/ `182.254.209.123`（公网），系统 OpenCloudOS。**不要在服务器上构建前端**（服务器只有 1.9GB 内存，构建会拖垮整站）；也不要改生产 MySQL 数据。

```bash
cd doctmanage && npm run build        # 本地构建，产物在 dist/（约 40MB）
# 把 dist 传到服务器作 dist.new（国内网络很快；不要用 tar 整包传，改动小时用 rsync 只传改动的文件）
rsync -az --delete -e "ssh -i ~/.ssh/id_ed25519_xiaomi15" dist/ root@100.87.117.119:/www/wwwroot/zhiyu/dist.new/
# 推代码触发 hook：hook 只做换位（dist.new → dist）+ 重启后端 + 生成 SEO
git push server main                   # server remote = ssh://root@100.87.117.119/www/wwwroot/zhiyu/deploy.git
```

推完验证（必须做）：`curl` 一遍 `https://www.zhiyur.cn/zhiyu/` 要返回 200；再看 `/www/wwwroot/zhiyu/logs/deploy.log` 里有 `DEPLOY_DONE`。部署后检查 dist 文件权限，nginx 用户要能读（之前出过 660 权限导致 403，修法是 `chmod -R a+rX`）。

## 3. PC 版（Windows 安装器）

在 Windows 本机直接编（原生构建，不用交叉编译）：

```bash
cd doctmanage && npm run build -- --base=./ --outDir dist-electron
cd src-tauri && cargo tauri build      # 或 npm run tauri build
```

产物：`src-tauri/target/release/bundle/nsis/知屿_1.15.0_x64-setup.exe`（版本号随当前版本文件走）。同时把绿色 zip（`target/release/bundle/` 下的 zip 或手动打包的 `zhiyu.exe + WebView2Loader.dll`）一并处理。
版本文件三处要一致（改版本时才动，平时别碰）：`doctmanage/package.json`、`doctmanage/src-tauri/tauri.conf.json`、`doctmanage/src-tauri/Cargo.toml`。

## 4. 安卓版（APK）

需要 JDK 17 + Android SDK（compileSdk/targetSdk 36）+ NDK 26.3.11579264。必须用项目自带的 Tauri CLI（`./node_modules/.bin/tauri`，2.11.5 版；npx 缓存里的 2.13.0 会让构建失败）：

```bash
cd doctmanage
npx vite build --base=./ --outDir dist-electron
./node_modules/.bin/tauri android build
```

产物是 arm64 单 ABI 的 APK，用项目 debug keystore 签名，可直接覆盖安装。版本号同样三处一致。

## 5. 下载页与应用内更新

安装包要上服务器的下载目录，网站下载页和应用内更新都从这里拿：

- 服务器目录：`/www/wwwroot/zhiyu/downloads/`
- 传 APK / Windows 安装器 / 绿色 zip 到该目录，传完 `chmod 644` 再验证 sha。
- 更新 `version.json`（字段：`version`、`apk_url`、`win_url`、`notes`）和 `checksums.json`（各文件的 sha256）。
- 注意：桌面端应用内更新下载的是绿色 zip（`win_url`），不是安装器 exe；直接给 yao 的是安装器 exe。

## 6. 工作方式（yao 定下的规矩）

- **三端独立发布**：网页 / PC / 安卓各走各的节奏，小修只推对应端，不联动重建。
- **攒一批再构建**：修复攒一批再构建/部署，不逐个推；构建前先跟 yao 对一下批次内容，构建开始即冻结，构建期间他新提的问题自动进下一批，不插队、不重打。
- **不要画效果图**：直接做出来，做完再说问题；每处改动要在真实浏览器里验证通过再提交。
- **设计语言**：暖纸底（#f5efe2）、棕色字、铜棕点缀（#9a6a35）、衬线展示字体、统一线条图标；不要白卡片（内容直接铺在暖纸底上，分区间只留细分隔线）、不要 emoji 图标、不要蓝紫渐变、不要 Element Plus 默认样式（提示一律走 `doctmanage/src/utils/toast.js` 的暖纸 pill，不要系统绿弹窗）。
- **版本管理**：每次发布先 bump 版本号、打 tag、留回滚路径；生产出问题先回滚再查原因。
- **敏感信息**：不要把任何密码、密钥、token 写进仓库或聊天记录；后端 `.env` 只放本地，绝不提交。
