# 部署文档

本文档介绍如何部署“考研笔记平台”的前端和后端服务。

## 目录结构

- `backend/`: 后端 Flask 服务
- `doctmanage/`: 前端 Vue 3 + Vite 项目
- `docs/`: 其他项目文档 (API, Markdown 规范等)

## 环境要求

- **操作系统**: Windows / Linux / macOS
- **Python**: 3.8+
- **Node.js**: 16+
- **MySQL**: 5.7+

## 1. 数据库配置

1.  确保 MySQL 服务已启动。
2.  创建一个数据库（可选，后端代码会自动尝试创建）：
    ```sql
    CREATE DATABASE doc_manager CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
    ```
3.  后端启动时会自动检查并创建 `docs` 表结构。

## 2. 后端部署 (Flask)

后端代码位于 `backend/` 目录。

### 步骤

1.  **进入目录**:
    ```bash
    cd backend
    ```

2.  **创建虚拟环境:**
    ```bash
    python -m venv .venv
    # Windows
    .venv\Scripts\activate
    # Linux/Mac
    source .venv/bin/activate
    ```

3.  **安装依赖**:
    ```bash
    pip install -r requirements.txt
    ```

4.  **配置环境变量**:
    在 `backend/` 目录下创建一个 `.env` 文件，填入以下内容（根据实际情况修改）：
    ```env
    DB_HOST=localhost
    DB_PORT=3306
    DB_USER=root
    DB_PASSWORD=your_password
    DB_NAME=doc_manager
    PORT=5000 # 可选，默认为 5000
    ```

5.  **启动服务**:
    ```bash
    python app.py
    ```
    服务默认运行在 `http://0.0.0.0:5000` (或您配置的端口)。

### 修改后端端口

如果您需要修改后端运行端口（例如改为 8000）：
1.  **方法一 (推荐)**: 在 `.env` 文件中添加或修改 `PORT` 变量：
    ```env
    PORT=8000
    ```
2.  **方法二**: 设置系统环境变量 `PORT`。

## 3. 前端部署 (Vue 3 + Vite)

前端代码位于 `doctmanage/` 目录。

### 开发环境运行

1.  **进入目录**:
    ```bash
    cd doctmanage
    ```

2.  **安装依赖**:
    ```bash
    npm install
    ```

3.  **启动开发服务器**:
    ```bash
    npm run dev
    ```
    访问终端显示的地址（通常为 `http://localhost:5173`）。

### 修改前端开发端口

如果需要修改开发服务器端口（例如改为 3000）：
```bash
npm run dev -- --port 3000
```
或者修改 `vite.config.js`：
```javascript
export default defineConfig({
  server: {
    port: 3000
  }
})
```

### 生产环境构建

1.  **进入目录**:
    ```bash
    cd doctmanage
    ```

2.  **安装依赖 (至关重要)**:
    ```bash
    npm install
    ```
    **说明**: 这一步会读取 `package.json`，下载所有依赖。

3.  **构建**:
    ```bash
    npm run build
    ```
    构建完成后，会生成 `dist` 目录。

4.  **部署**:
    将 `doctmanage/dist/` 目录下的所有文件复制到 Web 服务器（如 Nginx, Apache, IIS）的静态资源目录下。

    **Nginx 配置示例**:
    ```nginx
    server {
        listen 80;
        server_name your_domain.com;

        location / {
            root /path/to/doctmanage/dist;
            index index.html;
            try_files $uri $uri/ /index.html; # 支持 Vue Router History 模式
        }

        # 代理 API 请求到后端
        location /api {
            proxy_pass http://localhost:5000; # 如果修改了后端端口，请同步修改此处
            proxy_set_header Host $host;
            proxy_set_header X-Real-IP $remote_addr;
        }

        # 分享深链验证文件（2026-12-26）：静态文件在 dist/.well-known/
        # （源码 doctmanage/public/.well-known/），assetlinks.json 的
        # json 类型 nginx 自带；AASA 无扩展名，必须显式给 json 类型，
        # 否则 Apple 校验不过。线上放在宝塔 extension 目录
        # /www/server/panel/vhost/nginx/extension/zhiyu/deeplink-wellknown.conf
        location = /.well-known/apple-app-site-association {
            default_type application/json;
            try_files $uri =404;
        }
        location = /.well-known/assetlinks.json {
            default_type application/json;
            try_files $uri =404;
        }

        # MCP skill 固定地址（否则 /skill/... 被 SPA 回退成 index.html）
        location /skill/ {
            proxy_pass http://localhost:5000;
            proxy_set_header Host $host;
            proxy_set_header X-Real-IP $remote_addr;
        }

        # 头像/上传文件静态资源（否则 /uploads/... 直接 404）
        location /uploads {
            proxy_pass http://localhost:5000;
            proxy_set_header Host $host;
            proxy_set_header X-Real-IP $remote_addr;
        }
    }
    ```

### 关于路径前缀 `/zhiyu/`

前端 `vite.config.js` 配置了 `base: '/zhiyu/'`（与站点子路径部署保持一致），因此：

- 本地开发访问地址为 `http://localhost:5173/zhiyu/`（不是根路径）；登录/条款等路由均带 `/zhiyu` 前缀
- 构建产物（`dist/`）也需挂载在 `/zhiyu/` 子路径下：`http://your_domain.com/zhiyu/`
- 若部署在站点根路径，可去掉 `vite.config.js` 中的 `base` 配置后重新构建；保持 `/zhiyu/` 时 Nginx 子路径部署示例：

```nginx
location /zhiyu/ {
    alias /path/to/doctmanage/dist/;
    index index.html;
    try_files $uri $uri/ /zhiyu/index.html; # 支持 Vue Router History 模式
}
```

## 注意事项

- **防火墙**: 确保防火墙允许相应的端口访问（后端 5000，前端 80/443）。
- **API 地址**: 如果前后端分离部署在不同域名/端口，可能需要在前端代码中配置 `VITE_API_BASE_URL` 或修改 `proxy` 配置。当前项目默认使用相对路径 `/api` 配合 Nginx 反向代理。
- **SEO/分享卡片静态页**: `scripts/gen_seo.py`（2026-12-26 入仓）生成公开笔记（public_id + slug）与合集的静态页（OG/Twitter 卡片）、sitemap、robots。部署 hook 跑的是服务器 `/www/wwwroot/zhiyu/scripts/gen_seo.py`，git 推送不会更新那份——改了仓内版本必须手动同步到服务器同路径再部署。

## 首屏缓存头与真 404（2026-12-31 复核，待服务器 nginx 落地）

2026-12-31 线上实测：gzip 已开、无 brotli；HTML 与 /assets/ 均无
Cache-Control（靠 ETag 协商，每次回源校验）；未知路径 SPA 回退回
200（软 404）。以下片段需加进服务器 nginx 站点配置（宝塔 extension
目录或站点 conf），**尚未在生产生效**，加完 `nginx -t && nginx -s reload`
后用 `curl -sI` 复核。dist 产物侧已就绪：assets 文件名带 hash、
gen_seo 生成 404.html（noindex 的 SPA 壳）。

```nginx
# 带 hash 的构建产物：一年 immutable，浏览器不再回源校验
location /assets/ {
    add_header Cache-Control "public, max-age=31536000, immutable";
    try_files $uri =404;
}
# MathJax/截图/指南图等无 hash 静态文件：7 天缓存（内容极少变）
location ~* ^/(mathjax|shots|guide|sacl-guide)/ {
    add_header Cache-Control "public, max-age=604800";
    try_files $uri =404;
}
# HTML（含 SEO 静态页）：每次校验，部署后立刻拿到新版入口
location ~* \.html$ {
    add_header Cache-Control "no-cache";
}
# 真 404：未知路径回 404 状态 + 404.html（仍是 SPA 壳，人访问
# 看到应用内 NotFound 页，爬虫拿到真 404 不再收录软 404）
error_page 404 /404.html;
location = /404.html { internal; }
```

注意：SPA 路由（/download、/zhiyu/notes/<id> 等已知形态）仍走现有
try_files 回退到对应静态页/index；上面 error_page 只兜真正不存在的
路径，若现有 try_files 把一切都回退到 index，需先把回退收窄到已知
路由前缀再启用 error_page，避免把正常 SPA 深链打成 404。
brotli：宝塔 nginx 若已编 ngx_brotli 可开 `brotli on; brotli_types
text/html text/css application/javascript application/json image/svg+xml;`
未编模块则维持 gzip（实测已生效），不为此重编 nginx。
