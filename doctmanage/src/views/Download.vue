<!-- 知屿下载页：网页 / Windows / Android 三端并列 -->
<template>
  <div class="download-page">
    <div class="page-header">
      <p class="kicker">DOWNLOAD</p>
      <h1 class="title">下载<span class="grad">知屿</span></h1>
      <p class="desc">同一套账号与云端知识库 · 网页打开即用，客户端更适合长期学习</p>
    </div>

    <!-- 桌面客户端内：已安装提示 -->
    <div v-if="isDesktop" class="dl-card dl-card-installed">
      <div class="dl-ok">✅</div>
      <h2 class="dl-name">你正在使用知屿桌面版</h2>
      <p class="dl-hint">无需下载安装包；与网页版、安卓版数据实时同步。</p>
    </div>

    <!-- 三端并列 -->
    <div v-else class="plat-grid">
      <article class="plat-card">
        <div class="plat-ico">🌐</div>
        <h2>网页版</h2>
        <p class="plat-desc">浏览器直接使用，适合快速检索与轻量编辑，无需安装。</p>
        <a class="plat-btn" href="/zhiyu/learn">打开网页版</a>
        <p class="plat-meta">桌面 / 平板 / 手机浏览器均可</p>
      </article>

      <article class="plat-card featured">
        <div class="plat-badge">推荐</div>
        <div class="plat-ico">🖥️</div>
        <h2>Windows</h2>
        <p class="plat-desc">本地渲染更顺手，应用内自动更新，适合长期备考与写作。</p>
        <a class="plat-btn" :href="setupUrl" download>下载安装版</a>
        <a class="plat-link" :href="zipUrl" download>绿色免安装 zip</a>
        <p class="plat-meta">v1.12.2 · 约 26MB</p>
      </article>

      <article class="plat-card">
        <div class="plat-ico">📱</div>
        <h2>Android</h2>
        <p class="plat-desc">手机采集与碎片阅读，和网页版共用同一知识库。</p>
        <a class="plat-btn" :href="androidUrl" download>下载 APK</a>
        <p class="plat-meta">测试版 · 约 9MB · 需允许未知来源</p>
      </article>
    </div>

    <div class="dl-grid">
      <div class="dl-item">
        <div class="dl-ico">☁️</div>
        <h3>云端同步</h3>
        <p>多端登录同一账号，笔记与收藏实时一致。</p>
      </div>
      <div class="dl-item">
        <div class="dl-ico">⚡</div>
        <h3>本地渲染</h3>
        <p>桌面版公式、代码高亮本地计算，翻页更稳。</p>
      </div>
      <div class="dl-item">
        <div class="dl-ico">🔁</div>
        <h3>自动更新</h3>
        <p>桌面版启动检测新版本，可一键下载安装。</p>
      </div>
    </div>

    <div class="dl-steps">
      <h3 class="dl-sec-title">📦 Windows 安装步骤</h3>
      <ol class="dl-steps-list">
        <li>下载 <b>知屿安装器.exe</b>（约 26MB）；</li>
        <li>双击运行，按向导安装（默认到用户目录 AppData\Local\知屿）；</li>
        <li>完成后桌面会出现「知屿」快捷方式；</li>
        <li>若提示「无法验证发布者」：点「更多信息」→「仍要运行」；</li>
        <li>用网页版同一账号登录即可同步；新版会自动提示更新。</li>
      </ol>
      <p class="dl-text" style="margin-top:10px">绿色版：解压 zip 后直接运行「知屿.exe」，适合 U 盘携带或不想写注册表的场景。</p>
    </div>

    <div class="dl-steps" v-if="!isDesktop">
      <h3 class="dl-sec-title">⚠️ 被 Windows「智能应用控制」拦截？</h3>
      <p class="dl-text">新版 Windows 可能直接阻止未签名应用。可按下面步骤临时关闭（关闭后通常无法自行重新开启）：</p>
      <div class="sacl-steps">
        <div class="sacl-step" v-for="(s, i) in saclSteps" :key="i">
          <div class="sacl-no">{{ i + 1 }}</div>
          <div class="sacl-body">
            <p class="sacl-text">{{ s.text }}</p>
            <img class="sacl-img" :src="s.img" :alt="s.text" loading="lazy" />
          </div>
        </div>
        <p class="dl-warn">⚠️ 智能应用控制一旦关闭将无法重新开启（除非重装系统）。</p>
      </div>
    </div>

    <div class="dl-steps" v-if="!isDesktop">
      <h3 class="dl-sec-title">📱 安卓安装说明</h3>
      <p class="dl-text">下载 APK 后打开安装；系统若提示「未知来源」，在设置里允许本次安装即可。数据与网页版 / Windows 版互通。当前为测试包，功能仍在打磨。</p>
    </div>

    <div class="dl-steps" v-if="!isDesktop">
      <h3 class="dl-sec-title">🛠 服务器配置（可选）</h3>
      <p class="dl-text">默认已连云端，无需配置。若要切换服务器，在 exe 同目录新建 <code>config.json</code>：</p>
      <pre class="dl-code">{ "backend": "http://你的服务器" }</pre>
      <p class="dl-text">本地调试可写 <code>http://localhost:5000</code>。</p>
    </div>
  </div>
</template>

<script setup>
const setupUrl = 'https://www.zhiyur.cn/downloads/知屿安装器.exe'
const zipUrl = 'https://www.zhiyur.cn/downloads/zhiyu-win32-x64.zip'
const androidUrl = 'https://www.zhiyur.cn/downloads/zhiyu-android-debug.apk'
const isDesktop = typeof document !== 'undefined' && document.documentElement.classList.contains('desktop-electron')
const saclSteps = [
  { text: '打开 Windows 安全中心', img: './sacl-guide/sacl-1.webp' },
  { text: '进入「应用和浏览器控制」页面', img: './sacl-guide/sacl-2.webp' },
  { text: '打开「智能应用控制」设置', img: './sacl-guide/sacl-3.webp' },
  { text: '点击「关闭」按钮', img: './sacl-guide/sacl-4.webp' },
]
</script>

<style scoped>
.download-page {
  max-width: 980px;
  margin: 0 auto;
  padding: 96px 24px 80px;
}
.page-header { text-align: center; margin-bottom: 36px; }
.kicker {
  font-size: 12px; letter-spacing: 3px; color: var(--brand-1, #3b82f6);
  text-transform: uppercase; margin: 0 0 10px; font-weight: 700;
}
.title { font-size: 34px; margin: 0 0 10px; color: var(--text1, #e8ecf8); }
.grad { background: linear-gradient(120deg, var(--brand-1), var(--brand-2)); -webkit-background-clip: text; background-clip: text; color: transparent; }
.desc { color: var(--text2, #9aa4bd); margin: 0; font-size: 15px; }

.plat-grid {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 16px;
  margin-bottom: 28px;
}
.plat-card {
  position: relative;
  text-align: center;
  padding: 28px 18px 24px;
  border-radius: 18px;
  background: var(--card-bg, rgba(255,255,255,.05));
  border: 1px solid var(--border, rgba(255,255,255,.1));
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
}
.plat-card.featured {
  border-color: color-mix(in srgb, var(--brand-1) 45%, var(--border));
  background: linear-gradient(160deg, color-mix(in srgb, var(--brand-1) 10%, var(--card-bg)), var(--card-bg));
  box-shadow: 0 16px 40px color-mix(in srgb, var(--brand-1) 12%, transparent);
}
.plat-badge {
  position: absolute; top: 12px; right: 12px;
  font-size: 11px; font-weight: 700; color: #fff;
  background: linear-gradient(135deg, var(--brand-1), var(--brand-2));
  padding: 2px 8px; border-radius: 999px;
}
.plat-ico { font-size: 32px; line-height: 1; }
.plat-card h2 { margin: 4px 0 0; font-size: 18px; }
.plat-desc {
  margin: 0; font-size: 13px; color: var(--text2); line-height: 1.65;
  min-height: 3.2em;
}
.plat-btn {
  display: inline-flex; align-items: center; justify-content: center;
  margin-top: 8px; padding: 11px 22px; border-radius: 999px;
  background: linear-gradient(120deg, var(--brand-1, #3b82f6), var(--brand-2, #2563eb));
  color: #fff; font-size: 14px; font-weight: 700; text-decoration: none;
  box-shadow: 0 10px 24px rgba(59, 130, 246, .28);
  transition: transform .2s, box-shadow .2s;
}
.plat-btn:hover { transform: translateY(-2px); box-shadow: 0 14px 28px rgba(59, 130, 246, .4); }
.plat-link {
  font-size: 12.5px; color: var(--text2); text-decoration: underline;
  text-underline-offset: 3px;
}
.plat-link:hover { color: var(--brand-1); }
.plat-meta { margin: 4px 0 0; font-size: 12px; color: var(--text2); }

.dl-card {
  text-align: center; padding: 36px 24px; border-radius: 16px;
  background: var(--card-bg, rgba(255,255,255,.05));
  border: 1px solid var(--border, rgba(255,255,255,.1));
  margin-bottom: 28px;
}
.dl-card-installed { padding: 40px 24px; }
.dl-ok { font-size: 34px; margin-bottom: 10px; }
.dl-name { margin: 0 0 6px; font-size: 20px; }
.dl-hint { color: var(--text2); font-size: 13px; margin: 14px 0 0; }

.dl-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 16px; margin-bottom: 28px; }
.dl-item {
  padding: 20px; border-radius: 12px; text-align: center;
  background: var(--card-bg, rgba(255,255,255,.04));
  border: 1px solid var(--border, rgba(255,255,255,.08));
}
.dl-ico { font-size: 26px; margin-bottom: 8px; }
.dl-item h3 { margin: 0 0 8px; font-size: 15px; }
.dl-item p { margin: 0; font-size: 13px; color: var(--text2); line-height: 1.6; }

.dl-steps { margin-bottom: 24px; }
.dl-sec-title { font-size: 16px; margin: 0 0 12px; }
.dl-steps-list { margin: 0; padding-left: 20px; color: var(--text2); line-height: 2; font-size: 14px; }
.dl-text { color: var(--text2); font-size: 14px; line-height: 1.8; margin: 0 0 10px; }
.dl-text code { background: rgba(127, 127, 127, .15); padding: 2px 6px; border-radius: 4px; font-size: 13px; }
.dl-code {
  background: #0b1220; color: #93c5fd; padding: 12px 16px; border-radius: 8px;
  font-size: 13px; overflow-x: auto; margin: 0 0 12px; border: 1px solid rgba(255,255,255,.08);
}
.sacl-step { display: flex; gap: 14px; margin-bottom: 18px; }
.sacl-no {
  flex: 0 0 28px; height: 28px; border-radius: 50%;
  background: linear-gradient(120deg, var(--brand-1, #3b82f6), var(--brand-2, #2563eb));
  color: #fff; font-weight: 700; font-size: 14px;
  display: flex; align-items: center; justify-content: center;
}
.sacl-body { flex: 1; min-width: 0; }
.sacl-text { color: var(--text1); font-size: 14px; margin: 2px 0 8px; }
.sacl-img {
  max-width: 100%; border-radius: 10px;
  border: 1px solid var(--border, rgba(255, 255, 255, .12));
}
.dl-warn {
  color: #f59e0b; font-size: 13px; line-height: 1.7;
  padding: 10px 14px; border-radius: 8px;
  background: rgba(245, 158, 11, .08); border: 1px solid rgba(245, 158, 11, .25);
}

@media (max-width: 800px) {
  .download-page { padding: 100px 16px 60px; }
  .title { font-size: 28px; }
  .plat-grid { grid-template-columns: 1fr; }
  .dl-grid { grid-template-columns: 1fr; }
  .plat-desc { min-height: 0; }
}
</style>
