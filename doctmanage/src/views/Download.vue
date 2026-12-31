<!-- 知屿下载页：网页 / Windows / Android 三端并列 -->
<template>
  <div class="kb-site download-page">
    <div class="st-grain" aria-hidden="true"></div>
    <div class="st-wrap">
      <header class="st-head">
        <p class="st-kicker">{{ $t('DOWNLOAD · 多端同行') }}</p>
        <h1 class="st-title">{{ $t('下载知屿') }}</h1>
        <p class="st-desc">{{ $t('同一套账号与云端知识库 · 网页打开即用，客户端更适合长期学习') }}</p>
        <p class="dl-version" v-if="infoState === 'loading'">{{ $t('正在确认最新版本…') }}</p>
        <p class="dl-version" v-else>{{ $t('当前版本 v{v}', { v: version }) }}<span v-if="androidBuild">{{ $t(' · 安卓 build {n}', { n: androidBuild }) }}</span></p>
      </header>

      <p v-if="loadError" class="dl-loaderr" role="alert">
        {{ $t('最新版本信息没拉到，下面显示的是页面内置的版本号和安装包，可能不是最新版。') }}
        <button type="button" class="dl-retry" :disabled="loading" @click="loadInfo">{{ loading ? $t('正在重新加载…') : $t('重新加载') }}</button>
      </p>
      <p v-if="checksumsFailed" class="dl-loaderr" role="alert">
        {{ $t('文件大小和校验和（SHA-256）没拉到，下载后没法核对文件是否完整。') }}
        <button type="button" class="dl-retry" :disabled="loading" @click="loadInfo">{{ loading ? $t('正在重新加载…') : $t('重新加载') }}</button>
      </p>

      <!-- 桌面客户端内：已安装提示 -->
      <div v-if="isDesktop" class="dl-installed st-card reveal">
        <span class="dl-ok"><AppIcon name="check" /></span>
        <h2 class="dl-name">{{ $t('你正在使用知屿桌面版') }}</h2>
        <p class="dl-hint">{{ $t('无需下载安装包；与网页版、安卓版数据实时同步。') }}</p>
      </div>

      <!-- 三端并列 -->
      <div v-else class="plat-grid reveal">
        <article class="plat-card st-card" :class="{ featured: recommendedPlat === 'web' }">
          <span v-if="recommendedPlat === 'web'" class="plat-badge">{{ $t('推荐') }}</span>
          <span class="st-ic plat-ic"><AppIcon name="globe" /></span>
          <h2>{{ $t('网页版') }}</h2>
          <p class="plat-desc">{{ $t('浏览器直接使用，适合快速检索与轻量编辑，无需安装。') }}</p>
          <router-link class="st-btn solid plat-btn" :to="auth.isLogin ? '/zhiyu/learn' : '/zhiyu/notes'">{{ $t('打开网页版') }}</router-link>
          <p class="plat-meta">{{ infoState === 'loading' ? $t('正在确认最新版本…') : $t('v{v} · 打开即用', { v: version }) }}</p>
        </article>

        <article class="plat-card st-card">
          <span class="plat-badge soon">{{ $t('敬请期待') }}</span>
          <span class="st-ic plat-ic"><HomeIcon name="phone" /></span>
          <h2>iOS</h2>
          <p class="plat-desc">{{ $t('iPhone / iPad 客户端尚未上架 App Store，敬请期待。') }}</p>
          <router-link class="st-btn plat-btn" :to="auth.isLogin ? '/zhiyu/learn' : '/zhiyu/notes'">{{ $t('先用网页版') }}</router-link>
          <p class="plat-meta">{{ $t('iOS 暂未上架 · 网页版已可用') }}</p>
        </article>

        <article class="plat-card st-card">
          <span v-if="isWinStale" class="plat-badge soon">{{ $t('旧版') }}</span>
          <span v-else-if="winUnknown" class="plat-badge soon">{{ $t('未确认') }}</span>
          <span class="st-ic plat-ic"><HomeIcon name="monitor" /></span>
          <h2>Windows</h2>
          <p v-if="isWinStale" class="plat-desc">{{ $t('这是旧版安装包，功能停留在更新那会儿，手机版后来的新功能（宠物、商城、合集整本、AI 出题等）它都没有。新版电脑客户端还在做，先用网页版就是最新功能，账号数据互通。') }}</p>
          <p v-else-if="winUnknown" class="plat-desc">{{ $t('没确认到 Windows 包的版本，下面这个安装包可能是旧版、功能可能比手机版旧。想用最新功能先开网页版，账号数据互通。') }}</p>
          <p v-else class="plat-desc">{{ $t('本地渲染更顺手，适合长期备考与写作。') }}</p>
          <a class="st-btn copper plat-btn" :href="infoReady ? setupUrl : undefined" :aria-disabled="!infoReady" :class="{ 'dl-disabled': !infoReady }" download @click="guardDownload">{{ infoState === 'loading' ? $t('正在确认最新版本…') : $t('下载安装版') }}</a>
          <a class="plat-link" :class="{ 'dl-disabled': !infoReady }" :href="infoReady ? zipUrl : undefined" :aria-disabled="!infoReady" download @click="guardDownload">{{ $t('绿色免安装 zip') }}</a>
          <p class="plat-meta"><template v-if="infoState === 'loading'">{{ $t('正在确认最新版本…') }}</template><template v-else><span v-if="winBuild">build {{ winBuild }}</span><span v-if="winUpdated"> · {{ $t('更新于 {date}', { date: winUpdated }) }}</span><span v-if="isWinStale"> · {{ $t('手机版已到 build {n}', { n: androidBuild }) }}</span><span v-if="setupSize"> · {{ $t('安装版{size}', { size: setupSizeLabel }) }}</span></template></p>
          <p v-if="checksums['知屿安装器.exe']" class="plat-sha" tabindex="0" role="button" :aria-label="$t('复制 Windows 安装器完整 SHA256')" @keydown.enter.prevent.self="copySha('知屿安装器.exe')" @keydown.space.prevent.self="copySha('知屿安装器.exe')" @click="copySha('知屿安装器.exe')" :title="$t('点击复制完整 SHA256')">
            {{ $t('安装版') }} SHA256: {{ shortSha(checksums['知屿安装器.exe'].sha256) }}
            <span class="plat-sha-copy">{{ copiedKey === '知屿安装器.exe' ? $t('已复制') : (copyFailedKey === '知屿安装器.exe' ? $t('复制没成功，长按选中复制') : $t('复制')) }}</span>
          </p>
          <p v-if="checksums['zhiyu-win32-x64.zip']" class="plat-sha" tabindex="0" role="button" :aria-label="$t('复制 Windows 绿色版完整 SHA256')" @keydown.enter.prevent.self="copySha('zhiyu-win32-x64.zip')" @keydown.space.prevent.self="copySha('zhiyu-win32-x64.zip')" @click="copySha('zhiyu-win32-x64.zip')" :title="$t('点击复制完整 SHA256')">
            {{ $t('绿色版') }}<span v-if="zipSize"> {{ zipSizeLabel }}</span> SHA256: {{ shortSha(checksums['zhiyu-win32-x64.zip'].sha256) }}
            <span class="plat-sha-copy">{{ copiedKey === 'zhiyu-win32-x64.zip' ? $t('已复制') : (copyFailedKey === 'zhiyu-win32-x64.zip' ? $t('复制没成功，长按选中复制') : $t('复制')) }}</span>
          </p>
        </article>

        <article class="plat-card st-card" :class="{ featured: recommendedPlat === 'android' }">
          <span v-if="recommendedPlat === 'android'" class="plat-badge">{{ $t('推荐') }}</span>
          <span class="st-ic plat-ic"><HomeIcon name="phone" /></span>
          <h2>Android</h2>
          <p class="plat-desc">{{ $t('手机采集与碎片阅读，和网页版共用同一知识库。') }}</p>
          <a class="st-btn copper plat-btn" :href="androidUrl || undefined" :aria-disabled="!androidUrl" :class="{ 'dl-disabled': !androidUrl }" download @click="guardDownload">{{ infoState === 'loading' ? $t('正在确认最新版本…') : (androidUrl ? $t('下载 APK') : $t('版本没确认，重新加载后再下')) }}</a>
          <p class="plat-meta"><template v-if="infoState === 'loading'">{{ $t('正在确认最新版本…') }}</template><template v-else>v{{ version }}<span v-if="androidBuild"> · build {{ androidBuild }}</span><span v-if="androidSize"> · {{ $t('约 {size}', { size: androidSize }) }}</span>{{ $t(' · 需允许未知来源') }}</template></p>
          <p v-if="androidSha" class="plat-sha" tabindex="0" role="button" :aria-label="$t('复制 Android 安装包完整 SHA256')" @keydown.enter.prevent.self="copySha(androidFile)" @keydown.space.prevent.self="copySha(androidFile)" @click="copySha(androidFile)" :title="$t('点击复制完整 SHA256')">
            SHA256: {{ shortSha(androidSha) }}
            <span class="plat-sha-copy">{{ copiedKey === androidFile ? $t('已复制') : (copyFailedKey === androidFile ? $t('复制没成功，长按选中复制') : $t('复制')) }}</span>
          </p>
        </article>
      </div>

      <!-- 三端共性 -->
      <ul class="dl-points reveal">
        <li>
          <span class="st-ic"><AppIcon name="refresh" /></span>
          <div><b>{{ $t('云端同步') }}</b><span>{{ $t('多端登录同一账号，笔记与收藏实时一致。') }}</span></div>
        </li>
        <li>
          <span class="st-ic"><AppIcon name="zap" /></span>
          <div><b>{{ $t('本地渲染') }}</b><span>{{ $t('桌面版公式、代码高亮本地计算，翻页更稳。') }}</span></div>
        </li>
        <li>
          <span class="st-ic"><AppIcon name="download" /></span>
          <div><b>{{ $t('版本说明') }}</b><span>{{ isWinStale ? $t('Windows 包还是旧版、不会自己变成新版；想用最新功能先开网页版，新版电脑客户端出来后这里会换上。') : $t('桌面版与网页版、手机版共用同一账号。') }}</span></div>
        </li>
      </ul>

      <!-- Windows 安装步骤 -->
      <section class="dl-steps reveal">
        <header class="st-sec-head">
          <p class="st-sec-kicker">{{ $t('01 — INSTALL · 安装步骤') }}</p>
          <h2 class="st-sec-title">{{ $t('Windows 安装步骤') }}</h2>
        </header>
        <ol class="steps-list">
          <li><span class="st-num">01</span><p>{{ $t('下载') }} <b>知屿安装器.exe</b><span v-if="setupSize">{{ $t('（{size}）', { size: setupSizeLabel }) }}</span>{{ $t('；') }}</p></li>
          <li><span class="st-num">02</span><p>{{ $t('双击运行，按向导安装（默认到用户目录 ') }}AppData\Local\知屿{{ $t('）；') }}</p></li>
          <li><span class="st-num">03</span><p>{{ $t('完成后桌面会出现「知屿」快捷方式；') }}</p></li>
          <li><span class="st-num">04</span><p>{{ $t('若提示「无法验证发布者」：点「更多信息」→「仍要运行」；') }}</p></li>
          <li><span class="st-num">05</span><p>{{ $t('用网页版同一账号登录即可同步笔记') }}<span v-if="isWinStale">{{ $t('；这是旧版包，界面功能以更新日期那会儿为准') }}</span><span v-else-if="winUnknown">{{ $t('；没确认到这个包的版本，界面功能可能比手机版旧') }}</span>{{ $t('。') }}</p></li>
        </ol>
        <p class="dl-note">{{ $t('绿色版：解压 zip 后直接运行「知屿.exe」，适合 U 盘携带或不想写注册表的场景。') }}</p>
      </section>

      <!-- 智能应用控制拦截 -->
      <section class="dl-steps reveal" v-if="!isDesktop">
        <header class="st-sec-head">
          <p class="st-sec-kicker">{{ $t('02 — SMART APP CONTROL · 被拦截了？') }}</p>
          <h2 class="st-sec-title">{{ $t('被 Windows「智能应用控制」拦截？') }}</h2>
          <p class="st-sec-desc">{{ $t('新版 Windows 可能直接阻止未签名应用。可按下面步骤临时关闭（关闭后通常无法自行重新开启）。') }}</p>
        </header>
        <div class="sacl-steps">
          <div class="sacl-step" v-for="(s, i) in saclSteps" :key="i">
            <span class="st-num sacl-no">{{ String(i + 1).padStart(2, '0') }}</span>
            <div class="sacl-body">
              <p class="sacl-text">{{ $t(s.text) }}</p>
              <img class="sacl-img" :src="s.img" :alt="$t(s.text)" loading="lazy" />
            </div>
          </div>
        </div>
        <p class="dl-warn"><AppIcon name="alert-triangle" />{{ $t('智能应用控制一旦关闭将无法重新开启（除非重装系统）。') }}</p>
      </section>

      <!-- 安卓安装说明 -->
      <section class="dl-steps reveal" v-if="!isDesktop">
        <header class="st-sec-head">
          <p class="st-sec-kicker">{{ $t('03 — ANDROID · 安卓安装') }}</p>
          <h2 class="st-sec-title">{{ $t('安卓安装说明') }}</h2>
          <p class="st-sec-desc">{{ $t('下载 APK 后打开安装；系统若提示「未知来源」，在设置里允许本次安装即可。数据与网页版 / Windows 版互通。当前为测试包，功能仍在打磨。') }}</p>
        </header>
      </section>

      <!-- 服务器配置 -->
      <section class="dl-steps reveal" v-if="!isDesktop">
        <header class="st-sec-head">
          <p class="st-sec-kicker">{{ $t('04 — SERVER · 服务器配置（可选）') }}</p>
          <h2 class="st-sec-title">{{ $t('服务器配置') }}</h2>
          <p class="st-sec-desc">{{ $t('默认已连云端，无需配置。若要切换服务器，在 exe 同目录新建 ') }}<code>config.json</code>{{ $t('：') }}</p>
        </header>
        <pre class="dl-code">{{ $t('{ "backend": "http://你的服务器" }') }}</pre>
        <p class="dl-note">{{ $t('本地调试可写 ') }}<code>http://localhost:5000</code>{{ $t('。') }}</p>
      </section>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import pkg from '../../package.json'
import '@/design/site.css'
import { useSiteReveal } from '@/design/siteReveal.js'
import AppIcon from '@/design/AppIcon.vue'
import HomeIcon from '@/views/HomeIcon.vue'
import { useAuthStore } from '@/stores/auth.js'
import { fetchVersionInfo, fetchChecksums, downloadFileUrl, sizeText, sizeMbText, fileNameOf, winStale, fetchFileUpdated } from '@/utils/downloads.js'
import { t } from '@/i18n/index.js'

const auth = useAuthStore()

useSiteReveal()

// 版本与下载地址以服务器 version.json 为准（打包上传时更新），不再写死在前端——
// 写死的结果是安卓链接指向早已下线的旧文件名（404）、版本号停在旧版。
// 首屏竞态守卫：version.json 没回来之前不显包内旧版本号、下载按钮
// 不可点（以前先闪旧版号+写死旧 APK，手快就下到旧包）；确认失败
// 才退回包内版本号与约定文件名，并明说可能不是最新版。
const version = ref('')
const androidBuild = ref(0)
const winBuild = ref(0)
const winUpdated = ref('')
const isWinStale = computed(() => winStale(winBuild.value, androidBuild.value))
// 版本没确认到（拉取失败）时不许把 Windows 卡装作现行版：明说未确认、可能旧
const winUnknown = computed(() => infoState.value === 'failed')
const setupUrl = downloadFileUrl('知屿安装器.exe')
const zipUrl = ref(downloadFileUrl('zhiyu-win32-x64.zip'))
const androidUrl = ref('')
const infoState = ref('loading')  // loading | ready | failed
const infoReady = computed(() => infoState.value !== 'loading')
const guardDownload = (e) => { if (!infoReady.value) e.preventDefault() }
const androidFile = computed(() => fileNameOf(androidUrl.value))
const androidSha = computed(() => checksums.value[androidFile.value]?.sha256 || '')
const androidSize = computed(() => sizeMbText(checksums.value, androidFile.value))
const setupSize = computed(() => sizeText(checksums.value, '知屿安装器.exe'))
const zipSize = computed(() => sizeText(checksums.value, 'zhiyu-win32-x64.zip'))
const setupSizeLabel = computed(() => { const s = sizeMbText(checksums.value, '知屿安装器.exe'); return s ? t('约 ') + s : '' })
const zipSizeLabel = computed(() => { const s = sizeMbText(checksums.value, 'zhiyu-win32-x64.zip'); return s ? t('约 ') + s : '' })

// 按当前设备推荐下载项：安卓手机 → 安卓 APK，Windows 电脑 → 安装版，
// 其余（iPhone / iPad / Mac / 其他）→ 网页版（免安装，打开即用）
const recommendedPlat = computed(() => {
  const ua = (typeof navigator !== 'undefined' ? navigator.userAgent : '') || ''
  if (/Android/i.test(ua)) return 'android'
  // Windows 包是旧版，不标推荐；电脑上推荐先用网页版（最新功能）
  return 'web'
})

// ── 下载校验和（P0-1）：读服务器 downloads/checksums.json，部署时随安装包一起更新；
// 未部署 / 读取失败时不显示，不影响下载 ──
const checksums = ref({})
const copiedKey = ref('')
const copyFailedKey = ref('')
const shortSha = (s) => (s ? s.slice(0, 8) + '…' + s.slice(-4) : '')
const copySha = async (key) => {
  const h = checksums.value[key]?.sha256
  if (!h) return
  // 两条复制路都失败时不许报「已复制」：校验和抄错比没抄更误事
  let ok = false
  try { await navigator.clipboard.writeText(h); ok = true } catch {
    const ta = document.createElement('textarea')
    ta.value = h
    document.body.appendChild(ta)
    ta.select()
    try { ok = document.execCommand('copy') } catch { ok = false }
    ta.remove()
  }
  copiedKey.value = ok ? key : ''
  copyFailedKey.value = ok ? '' : key
  if (ok) setTimeout(() => { if (copiedKey.value === key) copiedKey.value = '' }, 2000)
}
const loading = ref(false)
const loadError = ref(false)
const checksumsFailed = ref(false)
let loadSeq = 0
async function loadInfo() {
  // 序号守卫：连点重试时慢的旧响应不许盖掉新响应（竞态闪旧版）
  const seq = ++loadSeq
  loading.value = true
  if (infoState.value !== 'ready') infoState.value = 'loading'
  try {
    const j = await fetchVersionInfo()
    if (seq !== loadSeq) return
    if (j.version) version.value = j.version
    if (j.apkUrl) androidUrl.value = j.apkUrl
    if (j.winUrl) zipUrl.value = j.winUrl
    androidBuild.value = j.androidBuild
    winBuild.value = j.winBuild
    if (winStale(j.winBuild, j.androidBuild)) fetchFileUpdated(downloadFileUrl(fileNameOf(zipUrl.value))).then(d => { if (seq === loadSeq) winUpdated.value = d })
    loadError.value = false
    infoState.value = 'ready'
  } catch {
    if (seq !== loadSeq) return
    loadError.value = true
    infoState.value = 'failed'
    // 确认失败才退内置版本号并明说可能不是最新版；安卓文件名带
    // build 号、写死必 404，确认不到就不给死链，重新加载后再下。
    if (!version.value) version.value = pkg.version
  }
  try {
    const cs = await fetchChecksums()
    if (seq !== loadSeq) return
    checksums.value = cs; checksumsFailed.value = false
  } catch { if (seq === loadSeq) checksumsFailed.value = true }
  if (seq === loadSeq) loading.value = false
}
onMounted(loadInfo)
const isDesktop = typeof document !== 'undefined' && document.documentElement.classList.contains('desktop-electron')
const saclSteps = [
  { text: '打开 Windows 安全中心', img: '/sacl-guide/sacl-1.webp' },
  { text: '进入「应用和浏览器控制」页面', img: '/sacl-guide/sacl-2.webp' },
  { text: '打开「智能应用控制」设置', img: '/sacl-guide/sacl-3.webp' },
  { text: '点击「关闭」按钮', img: '/sacl-guide/sacl-4.webp' },
]
</script>

<style scoped>
.download-page { background: var(--st-bg); }
.download-page .st-wrap { max-width: 1020px; }

/* 已安装提示 */
.dl-disabled { opacity: .55; cursor: not-allowed; pointer-events: none; }
.dl-version {
  margin: 10px 0 0;
  font-size: var(--fs-md);
  font-weight: var(--fw-bold);
  color: var(--st-copper);
  font-variant-numeric: tabular-nums;
}
.dl-loaderr {
  margin: 0 0 18px; padding: 10px 14px; border-radius: 12px; text-align: center;
  font-size: 13.5px; color: var(--st-ink2);
  background: rgba(154, 106, 53, .09); border: 1px solid rgba(154, 106, 53, .3);
}
.dl-retry {
  margin-left: 8px; box-sizing: border-box; line-height: 1.25; min-height: 40px; padding: 4px 14px; border-radius: 999px; cursor: pointer;
  border: 1px solid var(--st-copper); background: transparent;
  color: var(--st-copper); font: inherit; font-weight: var(--fw-bold);
}
.dl-retry:disabled { opacity: .5; cursor: wait; }
.dl-installed {
  text-align: center;
  padding: 28px var(--sp-6);
  margin-bottom: 20px;
}
.dl-ok {
  width: 44px;
  height: 44px;
  margin: 0 auto var(--sp-3);
  display: grid;
  place-items: center;
  border-radius: 50%;
  background: rgba(154, 106, 53, .12);
  border: 1px solid rgba(154, 106, 53, .35);
  color: var(--st-copper);
}
.dl-ok :deep(svg) { width: 24px; height: 24px; }
.dl-name { font-family: var(--st-serif); font-size: 19px; margin: 0 0 var(--sp-2); }
.dl-hint { color: var(--st-mute); font-size: 14px; margin: 0; }

/* 三端卡片 */
.plat-grid {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: var(--sp-4);
  margin-bottom: 36px;
}
.plat-card {
  position: relative;
  text-align: center;
  padding: 22px 18px 20px;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: var(--sp-2);
  transition: transform .22s ease, border-color .22s ease;
}
.plat-card:hover { transform: translateY(-3px); border-color: rgba(154, 106, 53, .45); }
.plat-card.featured { border-color: rgba(154, 106, 53, .5); background: var(--st-bg-soft); }
.plat-badge {
  position: absolute;
  top: 14px;
  right: 14px;
  font-size: var(--fs-xs);
  font-weight: var(--fw-bold);
  color: var(--btn-text-contrast, #fffdf6);
  background: var(--st-copper2);
  padding: 3px 10px;
  border-radius: 999px;
}
.plat-ic { margin-bottom: 6px; }
.plat-badge.soon {
  background: transparent;
  color: var(--st-mute);
  border: 1px solid var(--st-line);
}
.plat-card h2 { font-family: var(--st-serif); margin: var(--sp-1) 0 0; font-size: var(--fs-xl); }
.plat-desc { margin: 0; font-size: 13.5px; color: var(--st-mute); line-height: 1.65; min-height: 3.3em; }
.plat-btn { margin-top: 8px; }
.plat-link {
  display: inline-flex; align-items: center; min-height: 40px;
  font-size: var(--fs-md);
  color: var(--st-mute);
  text-decoration: underline;
  text-underline-offset: 3px;
}
.plat-link:hover { color: var(--st-copper); }
.plat-meta { margin: 6px 0 0; font-size: var(--fs-sm); color: var(--st-mute); font-variant-numeric: tabular-nums; }
.plat-sha { margin: 6px 0 0; font-size: var(--fs-xs); color: var(--st-mute); font-family: ui-monospace, SFMono-Regular, Menlo, monospace; cursor: pointer; word-break: break-all; }
.plat-sha-copy { color: var(--st-copper); margin-left: 6px; font-family: inherit; }

/* 三端共性：细线行 */
.dl-points {
  margin: 0 0 40px;
  padding: 0;
  list-style: none;
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 0 40px;
}
.dl-points li {
  display: flex;
  gap: var(--sp-4);
  padding: 14px 0;
  border-top: 1px solid var(--st-line);
  border-bottom: 1px solid var(--st-line);
  align-items: flex-start;
}
.dl-points b { display: block; font-size: var(--fs-base); margin-bottom: var(--sp-1); }
.dl-points span span { display: block; font-size: var(--fs-md); color: var(--st-mute); line-height: 1.7; }

/* 步骤区块 */
.dl-steps { margin-bottom: 40px; }
.steps-list { margin: 0; padding: 0; list-style: none; }
.steps-list li {
  display: flex;
  gap: 20px;
  align-items: baseline;
  padding: 10px var(--sp-1);
  border-top: 1px solid var(--st-line);
}
.steps-list li:last-child { border-bottom: 1px solid var(--st-line); }
.steps-list .st-num { font-size: var(--fs-base); flex: none; }
.steps-list p { margin: 0; font-size: 14.5px; line-height: 1.8; color: var(--st-ink2); }
.steps-list b { color: var(--st-ink); }
.dl-note { font-size: 14px; color: var(--st-mute); line-height: 1.8; margin: 18px 0 0; }
.dl-note code,
.st-sec-desc code {
  background: rgba(154, 106, 53, .12);
  border: 1px solid rgba(154, 106, 53, .25);
  padding: 2px 7px;
  border-radius: 6px;
  font-size: var(--fs-md);
  color: var(--st-ink);
}

/* 智能应用控制步骤 */
.sacl-steps { display: flex; flex-direction: column; gap: 0; }
.sacl-step { display: flex; gap: 16px; padding: 14px 0; border-top: 1px solid var(--st-line); }
.sacl-step:last-child { border-bottom: 1px solid var(--st-line); }
.sacl-no { font-size: var(--fs-base); flex: none; padding-top: 2px; }
.sacl-body { flex: 1; min-width: 0; }
.sacl-text { color: var(--st-ink); font-size: 14.5px; margin: 0 0 var(--sp-3); }
.sacl-img {
  max-width: 100%;
  border-radius: 14px;
  border: 1px solid var(--st-line);
}
.dl-warn {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  margin: 20px 0 0;
  padding: 12px 16px;
  border-radius: 14px;
  font-size: 13.5px;
  line-height: 1.7;
  color: var(--st-ink2);
  background: rgba(154, 106, 53, .09);
  border: 1px solid rgba(154, 106, 53, .3);
}
.dl-warn :deep(svg) { width: 18px; height: 18px; color: var(--st-copper); margin-top: 1px; }

/* 服务器配置代码块 */
.dl-code {
  background: var(--st-dark);
  color: #f5efe2;
  padding: 14px 18px;
  border-radius: 14px;
  font-size: 14px;
  line-height: 1.7;
  overflow-x: auto;
  margin: 0;
  font-family: ui-monospace, 'SF Mono', Menlo, Consolas, monospace;
}

@media (max-width: 800px) {
  /* 移动端下载卡片：两列横向铺开（2×2），不再居中竖着叠满一页；
     卡片收紧、绿色免安装链接收起；校验和不收——手机正是下 APK
     的设备，藏了就没法核对（2026-12-29 复核） */
  .plat-grid { grid-template-columns: repeat(2, 1fr); gap: var(--sp-3); }
  /* 手机上先给真能下的：网页/Android 第一排，旧版 Windows/iOS 占位第二排
     （DOM 顺序不动，桌面四列仍是网页/iOS/Windows/Android） */
  .plat-card:nth-child(1) { order: 1; }
  .plat-card:nth-child(4) { order: 2; }
  .plat-card:nth-child(3) { order: 3; }
  .plat-card:nth-child(2) { order: 4; }
  .plat-card { padding: 22px var(--sp-3) 18px; }
  .plat-card h2 { font-size: 17px; }
  .plat-desc { min-height: 0; font-size: 12.5px; }
  .plat-link { display: none; }
  .plat-sha { font-size: 10px; }
  .plat-badge { top: 10px; right: 10px; font-size: 10px; padding: 2px var(--sp-2); }
  .dl-points { grid-template-columns: 1fr; gap: 0; }
  .dl-points li { border-bottom: none; padding: var(--sp-4) 0; }
  .dl-points li:last-child { border-bottom: 1px solid var(--st-line); }
  .sacl-step { gap: 14px; }
  .dl-loaderr { text-align: left; }
  .dl-retry { display: block; margin: 8px 0 0; }
}
</style>
