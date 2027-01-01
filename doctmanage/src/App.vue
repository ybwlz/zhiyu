<script setup>
import { ref, computed, onMounted, onUnmounted, defineAsyncComponent } from 'vue'
import { useAuthStore } from '@/stores/auth.js'
import { useRoute, useRouter } from 'vue-router'
import toast from '@/utils/toast.js'
import NavBar from '@/components/NavBar.vue'
import AppShell from '@/shells/app/AppShell.vue'
import { isAppShell, isAndroidApp } from '@/utils/env.js'
import { dismissKey, isNewer } from '@/buildInfo.js'
import { themeState } from '@/design/theme.js'
import MobileHeader from '@/shells/mobile/MobileHeader.vue'
import MobileTabBar from '@/shells/mobile/MobileTabBar.vue'
import CaptureSheet from '@/components/CaptureSheet.vue'
import SkyBackground from '@/components/SkyBackground.vue'
import MinimalBackground from '@/components/MinimalBackground.vue'
import PaperBackground from '@/design/PaperBackground.vue'
// AI 助手异步加载（2026-12-27 性能批）：它带 markdown-it+katex，
// 静态进 App 会让官网首屏也拉这几百 KB；应用层打开后再加载
const AIAssistant = defineAsyncComponent(() => import('@/components/AIAssistant.vue'))
import ToolBall from '@/components/ToolBall.vue'
import MyMenu from '@/components/MyMenu.vue'
import WindowControls from '@/components/WindowControls.vue'
import UpdateNotice from '@/components/UpdateNotice.vue'
import UpdateDialog from '@/components/UpdateDialog.vue'
import pkg from '../package.json'
import { t } from '@/i18n/index.js'

const auth = useAuthStore()
const route = useRoute()
const router = useRouter()
// 会话过期（api 401 事件）：明说并跳登录带回跳，重新登录后回这一页；
// 编辑中的内容有本地暂存（EditNote localStorage 草稿），回来不丢。
// 游客页（官网/广场）过期只清态明说，不强拉去登录墙。
const onSessionExpired = (e) => {
  const wasLogin = auth.isLogin
  auth.clearAuth()
  if (!wasLogin || route.path === '/login') return
  const reason = e?.detail?.reason
  toast.warning(reason ? t('登录已失效：{reason}，重新登录后会回到这一页', { reason }) : t('登录过期了，重新登录后会回到这一页'))
  if (route.path.startsWith('/zhiyu/')) {
    router.push({ path: '/login', query: { redirect: route.fullPath } })
  }
}
// 多标签页：别的标签登出/登录，本页同步，不留假登录态
const onStorageSync = (e) => {
  if (e.key === 'kb_token' || e.key === 'kb_user' || e.key === null) auth.syncFromStorage()
}
onMounted(() => {
  window.addEventListener('zhiyu:session-expired', onSessionExpired)
  window.addEventListener('storage', onStorageSync)
})
onUnmounted(() => {
  window.removeEventListener('zhiyu:session-expired', onSessionExpired)
  window.removeEventListener('storage', onStorageSync)
})
// 断网感知（与 App 口径一致）：断网时顶部细条明说「下面是之前的内容」，
// 不让各页把失败装成空；恢复时广播 zhiyu:net-recovered，当前页自动刷新。
const netOffline = ref(typeof navigator !== 'undefined' && navigator.onLine === false)
const onNetOffline = () => { netOffline.value = true }
const onNetOnline = () => {
  const wasOffline = netOffline.value
  netOffline.value = false
  if (wasOffline) {
    toast.success(t('网络恢复了，正在刷新'))
    window.dispatchEvent(new CustomEvent('zhiyu:net-recovered'))
  }
}
onMounted(() => {
  window.addEventListener('offline', onNetOffline)
  window.addEventListener('online', onNetOnline)
})
onUnmounted(() => {
  window.removeEventListener('offline', onNetOffline)
  window.removeEventListener('online', onNetOnline)
})
// 启动时用最新 /auth/me 刷新登录用户信息（后端字段有更新时，localStorage 旧缓存也能补上 public_id 等新字段）
onMounted(() => { auth.fetchMe() })

// ── 手机端应用内更新（安卓 APK）：桌面已有 UpdateNotice（走 window.desktop），手机版原来直接跳过，
//    用户每次都要手动下安装包。改成：读服务端 /downloads/version.json，比当前版新就弹牛客式更新弹窗，
//    点「立即更新」直接打开 APK 下载链接；取不到 version.json（部署还没上）就静默不打扰。
//    “新”按 buildInfo.js 的 isNewer 判：version 更新，或 version 相同但安卓 build 号更大
//    （如手机装的 build25 也是 1.15.0，服务端 build26 也要弹）；“不再提醒”按 version+build 存。
const appVersion = pkg.version
const updateInfo = ref(null)
const dismissUpdate = () => {
  try { localStorage.setItem('kb-update-dismissed', dismissKey(updateInfo.value)) } catch (e) {}
  updateInfo.value = null
}
onMounted(async () => {
  // 只在安卓 App 壳里才查更新：以前用 /Android/i.test(UA)，
  // 手机浏览器（Chrome/夸克/微信内置浏览器）的 UA 也含 Android，
  // 导致在官网首页也会弹更新窗、把首页盖住。App 壳的 UA 含 zhiyu/<版本>，
  // 普通浏览器没有，用 isAndroidApp() 判定才准。
  if (!isAndroidApp()) return
  try {
    const ctrl = new AbortController()
    const t = setTimeout(() => ctrl.abort(), 5000)
    const r = await fetch('https://www.zhiyur.cn/downloads/version.json', { signal: ctrl.signal })
    clearTimeout(t)
    if (!r.ok) return
    const d = await r.json()
    if (!d || !d.version) return
    const dismissed = localStorage.getItem('kb-update-dismissed') || ''
    if (isNewer(d) && dismissKey(d) !== dismissed) updateInfo.value = d
  } catch (e) { /* 取不到就静默：更新通道还没部署 */ }
})

// ── 移动端布局（≤900px，与 NavBar/Home 断点一致）──
// 移动端：隐藏桌面导航栏，改用 MobileHeader（左上 AI 入口 + ✉️/🔔）+ MobileTabBar
// 初值同步取一次，避免首帧按桌面渲染再切换（悬浮球等会闪一下）
const mq = typeof window !== 'undefined' ? window.matchMedia('(max-width: 900px)') : null
const isMobile = ref(!!(mq && mq.matches))
// ── 平板竖屏（P1-26）：768–900px 不再是手机——横竖屏都保留左侧栏，不挂手机底栏。
//    手机分水岭改到 767px：isPhone 只决定手机壳（MobileHeader / MobileTabBar / 悬浮球），
//    isMobile（900px）仍负责官网层（≤900px 的官网仍用 MobileHeader）与 page-shell 的移动类。
const mqPhone = typeof window !== 'undefined' ? window.matchMedia('(max-width: 767px)') : null
const isPhone = ref(!!(mqPhone && mqPhone.matches))
const captureOpen = ref(false)
// 「我的」枢纽页里的「采集」入口：发 zhiyu:capture 事件打开采集面板
// （底部栏的 ＋ 按钮已拿掉，采集不再占 tab 位）
const onCaptureEvent = () => { captureOpen.value = true }
onMounted(() => { window.addEventListener('zhiyu:capture', onCaptureEvent) })
onUnmounted(() => { window.removeEventListener('zhiyu:capture', onCaptureEvent) })
// 设置页“检查更新”手动触发：安卓在设置里点了检查更新、有新版时发 zhiyu-show-update 事件，
// 这里直接弹出更新弹窗（和开机自动检查同一张弹窗；Settings 已清掉 kb-update-dismissed 标记）
const onShowUpdateEvent = (e) => {
  const d = e && e.detail
  if (d && isNewer(d)) updateInfo.value = d
}
onMounted(() => { window.addEventListener('zhiyu-show-update', onShowUpdateEvent) })
onUnmounted(() => { window.removeEventListener('zhiyu-show-update', onShowUpdateEvent) })
const syncMobile = () => { isMobile.value = !!(mq && mq.matches) }
const syncPhone = () => { isPhone.value = !!(mqPhone && mqPhone.matches) }
onMounted(() => {
  syncMobile()
  syncPhone()
  if (mq) {
    if (mq.addEventListener) mq.addEventListener('change', syncMobile)
    else mq.addListener(syncMobile)
  }
  if (mqPhone) {
    if (mqPhone.addEventListener) mqPhone.addEventListener('change', syncPhone)
    else mqPhone.addListener(syncPhone)
  }
})
onUnmounted(() => {
  if (mq) {
    if (mq.removeEventListener) mq.removeEventListener('change', syncMobile)
    else mq.removeListener(syncMobile)
  }
  if (mqPhone) {
    if (mqPhone.removeEventListener) mqPhone.removeEventListener('change', syncPhone)
    else mqPhone.removeListener(syncPhone)
  }
})

// AI 独立页：整屏，不挂任何全局导航（顶部栏 / 底部五栏 / 悬浮球全部让位）
const isAiPage = computed(() => route.path === '/zhiyu/ai')
// 全屏阅读器（/zhiyu/notes/:key，注意不是 /zhiyu/notes 广场）：
// 侧栏、顶栏、底部栏、悬浮球全部让位，像微信读书一样只剩正文。
// /zhiyu/notes 本身（无 key）是笔记广场，不算阅读器。
const isReader = computed(() => route.path.startsWith('/zhiyu/notes/'))
// 消息页全屏（像阅读器一样）：不挂左侧栏与顶栏，会话列表 + 对话区铺满整屏
const isMessagesFull = computed(() => route.path === '/zhiyu/messages')
// 编辑页全屏（同理）：/zhiyu/edit 与 /zhiyu/edit/:id；注意 /zhiyu/edit-profile 不算
const isEditorFull = computed(() => route.path === '/zhiyu/edit' || route.path.startsWith('/zhiyu/edit/'))
// 管理后台全屏（批次 12）：/zhiyu/admin-panel 脱离应用壳，只留 AdminPanel 自己的侧栏；
// AdminPanel 的 .ap-side 是 fixed left:0 top:0 的独立导航，包进 AppShell 会和壳侧栏叠在同一列。
const isAdminFull = computed(() => route.path === '/zhiyu/admin-panel')
// 应用层（/zhiyu/*）：官网层即使已登录也不挂应用底栏/采集
const isAppLayer = computed(() => route.path === '/zhiyu' || route.path.startsWith('/zhiyu/'))
// 桌面网页版的应用壳：左侧导航（不含总览）；
// 桌面 Tauri 切左侧栏（审计 §2.3）：灰度开关 localStorage zhiyu-desktop-sidebar，
//   2026-11-30 起默认开（用户定稿：PC 用左侧栏，顶栏只留给官网层）；
//   想回旧顶栏可把开关设为 'off'。
//   开关开时：桌面进侧栏（只排除安卓，不再排除整个客户端）；
//   开关关时：旧行为（客户端一律走顶部 NavBar）。
//   注意不能直接删 !isAppShell()，否则安卓平板（宽 >900px）也会进侧栏——安卓没有窗口按钮，侧栏顶栏拖拽区无意义。
const desktopSidebar = (() => {
  try { return localStorage.getItem('zhiyu-desktop-sidebar') !== 'off' } catch (e) { return true }
})()
const isWebAppShell = computed(() => !isPhone.value && !isAiPage.value && !isReader.value && !isMessagesFull.value && !isEditorFull.value && !isAdminFull.value && isAppLayer.value && (desktopSidebar ? !isAndroidApp() : !isAppShell()))
// 手机顶栏：手机（≤767px）全层显示；平板竖屏 768–900px 的应用层改走左侧栏，不再挂手机顶栏，
// 但官网层 ≤900px 仍用手机顶栏（NavBar 在 ≤900px 只剩汉堡菜单，官网窄屏仍需 MobileHeader）。
// 管理后台全屏页自带导航，不挂手机顶栏。
const showMobileHeader = computed(() => !isAiPage.value && !isReader.value && !isAdminFull.value && (isPhone.value || (isMobile.value && !isAppLayer.value)))

// ── 应用层主题：不强制切暖纸。主题是用户在设置页里显式选的（全站生效），
// 进出应用层不再自动改主题——2026-11-30 用户要求主题只在设置页里改，
// 顶栏的主题下拉已删；之前守卫把应用内一切主题都拉回暖纸，设置页的选项是假的。
// 默认墨白（theme.js getTheme 无保存记录时返回 inkwhite，与 App 定案一致）。
const showUninstall = ref(false)
const uninstPct = ref(0)
const uninstMsg = ref('准备卸载…')
const uninstDone = ref(false)
onMounted(async () => {
  if (window.desktop?.isUninstallMode) {
    try {
      if (await window.desktop.isUninstallMode()) {
        showUninstall.value = true
        try {
          await window.__TAURI__.event.listen('uninstall-progress', (e) => {
            uninstPct.value = e.payload.pct
            uninstMsg.value = e.payload.msg
            if (e.payload.pct >= 100) uninstDone.value = true
          })
        } catch (err) { /* 忽略 */ }
        window.desktop?.uninstallApp?.()
      }
    } catch (e) { /* 忽略 */ }
  }
})
</script>

<template>
  <!-- 键盘第一下 Tab 出现：跳过顶栏/侧栏直达正文 -->
  <a class="skip-link" href="#main-content">{{ $t('跳到主要内容') }}</a>
  <div v-if="netOffline" class="net-offline-bar" role="status">{{ $t('网络断了，下面是之前的内容，恢复后会自动刷新') }}</div>
  <!-- 全局主题背景：所有页面统一（首页/文档/日志/记录/引导/登录/书房） -->
  <Transition name="bg-fade" mode="out-in">
    <!-- 玄黑/墨白/商城主题走素底背景（变量驱动）；蓝天/暖纸保留各自氛围背景。
         原深空星际的星空背景随并档退役（App 里星空挪进主题包，网页不单独挂）。 -->
    <SkyBackground v-if="themeState.id === 'sky'" />
    <PaperBackground v-else-if="themeState.id === 'paper'" />
    <MinimalBackground v-else />
  </Transition>

  <!-- 桌面端顶部导航；应用层（网页版）改用左侧应用壳，不再挂顶栏；
       移动端由 MobileHeader 接管（见 script 里的 isMobile）
       AI 独立页（/ai）是整屏页面：不显示任何全局导航栏 -->
  <NavBar v-if="!isMobile && !isAiPage && !isReader && !isMessagesFull && !isEditorFull && !isAdminFull && !isWebAppShell" />
  <MobileHeader v-if="showMobileHeader" />

  <!-- 桌面网页版应用壳：左侧导航 + 内容区（总览不在导航里，点 logo 回今日简报） -->
  <AppShell v-if="isWebAppShell">
    <router-view :key="$route.path.startsWith('/zhiyu/edit') ? $route.fullPath : undefined" />
  </AppShell>

  <!-- AI 独立页：必须渲染路由（AiPage 里是 full-page 的 AIAssistant）；
       之前 v-if 掉了 router-view 导致整页只剩背景 = 白屏 -->
  <main v-else-if="!isAiPage" id="main-content" tabindex="-1" class="page-shell" :class="{ 'is-mobile': isMobile, 'has-tabbar': isMobile && isAppLayer && !isReader && !isAdminFull }">
    <router-view :key="$route.path.startsWith('/zhiyu/edit') ? $route.fullPath : undefined" />
  </main>
  <router-view v-else />

  <!-- 移动端底部五栏 + 采集面板：只在应用层（/zhiyu/*）显示，游客也有——
       主 tab 页不挂顶栏，游客再没底栏就没有任何登录/导航入口，被困在广场；
       游客点首页/消息走守卫唤登录带回跳，点「我」去登录，广场/阅览室直达可逛。
       官网层即使已登录也不挂应用底栏。AI 独立页也不显示。
       采集面板由「我的」枢纽页的采集入口（zhiyu:capture 事件）打开。
       管理后台全屏页不挂底栏；采集面板桌面网页版也渲染（居中弹窗），不再只限手机。 -->
  <MobileTabBar v-if="isPhone && !isAiPage && !isReader && !isAdminFull && isAppLayer" />
  <CaptureSheet v-if="isAppLayer" v-model:open="captureOpen" />

  <AIAssistant v-if="isAppLayer && !isAdminFull && !isAiPage && !isReader" />
  <!-- AI 悬浮球：桌面端保留（宽屏不挡内容）；移动端不显示——左上角已有 AI 头像入口，
       且悬浮球会压住页面右下角的按钮（到顶/到底、操作按钮等）。
       /ai 独立页也不显示。 -->
  <ToolBall v-if="isAppLayer && !isAdminFull && !isAiPage && !isReader && !isPhone" />
  <!-- 我的菜单抽屉（全局）：侧栏知屿旁的汉堡 / 手机顶栏汉堡发事件打开；登录后挂载 -->
  <MyMenu v-if="auth.isLogin && !isAiPage && !isReader" />
  <WindowControls />
  <UpdateNotice />
  <UpdateDialog v-if="updateInfo" :info="updateInfo" :current="appVersion" @close="dismissUpdate" />

  <!-- 卸载进度（卸载模式启动时：进度条，与安装器同款） -->
  <div v-if="showUninstall" class="uninstall-mask">
    <div class="uninstall-modal">
      <div class="um-head"><b>{{ $t(uninstDone ? '卸载完成' : '正在卸载') }}</b></div>
      <div class="um-body">
        <div class="um-bar"><div class="um-fill" :style="{ width: uninstPct + '%' }"></div></div>
        <p class="um-msg">{{ $t('{msg}（{pct}%）', { msg: $t(uninstMsg), pct: uninstPct }) }}</p>
      </div>
    </div>
  </div>
</template>

<style>
/* 断网细条：贴顶居中，不挡内容操作；主题色驱动，玄黑下也可读 */
.net-offline-bar {
  position: fixed; top: calc(env(safe-area-inset-top, 0px) + 62px); left: 50%; transform: translateX(-50%);
  z-index: 100000; max-width: calc(100vw - 32px); box-sizing: border-box;
  padding: 7px 14px; border-radius: 999px; text-align: center; white-space: nowrap;
  font-size: 12.5px; line-height: 1.4; color: var(--text1);
  background: color-mix(in srgb, #c65b4e 14%, var(--card-bg));
  border: 1px solid color-mix(in srgb, #c65b4e 45%, transparent);
  box-shadow: var(--shadow-1);
}
@media (max-width: 340px) { .net-offline-bar { white-space: normal; } }
/* ── P1-24 桌面顶栏收缩：940–1100px ──
   NavBar.vue 不在本轮文件范围，收缩策略放在应用根组件的全局样式里。
   桌面窗口最小宽已是 1080px（lib.rs），顶栏链接共约 650px + 品牌 90px + 右侧 200px +
   窗口按钮预留 138px ≈ 1080px，刚好顶满；窗口再窄一点或官网层链接稍多就会挤压。
   策略按审计改法：链接收紧（字号/内边距）+ 链接区横向滚动兜底（不裁链接、不换行），
   汉堡菜单在桌面是死代码（NavBar 自身 @media 900px 以下才显示，桌面最小 1080px 永远到不了），
   这里不重复隐藏它，删它属于 NavBar.vue 的后续清理。 */
@media (min-width: 940px) and (max-width: 1100px) {
  .kb-navbar .nav-inner { gap: var(--sp-3); }
  .kb-navbar .nav-links { overflow-x: auto; scrollbar-width: none; }
  .kb-navbar .nav-links::-webkit-scrollbar { display: none; }
  .kb-navbar .nav-link { padding-left: var(--sp-2); padding-right: var(--sp-2); font-size: var(--fs-md); }
  .kb-navbar .nav-link.active::after { left: 8px; right: 8px; }
}
/* 卸载确认弹窗（覆盖层，桌面版卸载模式，与安装器卸载页同款：胶囊按钮） */
.uninstall-mask {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, .62);
  backdrop-filter: blur(8px);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 99999;
}
.uninstall-modal {
  background: var(--bg-1);
  border: 1px solid var(--border);
  border-radius: var(--r-lg);
  width: 400px;
  max-width: 92vw;
  box-shadow: 0 24px 64px rgba(0, 0, 0, .4);
  overflow: hidden;
}
html[data-theme="black"] .uninstall-modal { background: #141416; }
html[data-theme="sky"] .uninstall-modal,
html[data-theme="inkwhite"] .uninstall-modal { background: #ffffff; }
.um-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 18px 20px 0;
  font-size: var(--fs-lg);
  font-weight: var(--fw-xbold);
  color: var(--text1);
}
.um-close {
  background: none;
  border: none;
  color: var(--text2);
  font-size: 14px;
  cursor: pointer;
  padding: var(--sp-1) 6px;
  border-radius: 6px;
}
.um-close:hover { background: rgba(255,255,255,.08); color: var(--text1); }
.um-body { padding: var(--sp-3) 20px var(--sp-1); font-size: 13.5px; color: var(--text2); line-height: 1.7; }
.um-foot { display: flex; justify-content: flex-end; gap: var(--sp-3); padding: var(--sp-4) 20px 18px; }
/* 与安装器一致的胶囊按钮 */
.um-btn {
  padding: 10px 26px;
  border: 1px solid var(--glass-border);
  border-radius: 999px;
  font-size: 14px;
  cursor: pointer;
  background: rgba(255, 255, 255, .06);
  color: var(--text1);
  transition: background .18s;
}
.um-btn:hover { background: rgba(255, 255, 255, .12); }
.um-btn.danger {
  background: rgba(239, 68, 68, .16);
  color: #f87171;
  font-weight: var(--fw-bold);
  border-color: rgba(239, 68, 68, .35);
}
.um-btn.danger:hover { background: rgba(239, 68, 68, .28); }
.um-bar { height: 14px; border-radius: 7px; background: rgba(255,255,255,.08); border: 1px solid var(--glass-border); overflow: hidden; margin: 14px 0 10px; }
.um-fill { height: 100%; border-radius: 7px; background: linear-gradient(135deg, #3b82f6, #2563eb); transition: width .25s; }
.um-msg { font-size: var(--fs-md); color: var(--text2); margin: 0; }

/* 阅读页一键沉浸（NoteReader focusMode）：只藏全局导航/AI 球/宠物球，
   不借 body.immersive——那套还会藏选区批注浮层、强压阅读页顶距，沉浸里批注要能用 */
body.reader-focus .kb-navbar,
body.reader-focus .ai-assistant,
body.reader-focus .tball {
  display: none !important;
}

/* 沉浸式阅读：隐藏全局导航 */
body.immersive .kb-navbar {
  display: none !important;
}
body.immersive .ai-assistant,
body.immersive .tball {
  display: none !important;
}
/* 沉浸时隐藏选中文字的「引用」定位浮层（Teleport 到 body，需全局规则） */
body.immersive .sel-tip {
  display: none !important;
}
/* 沉浸时：导航栏隐藏，Menu/大纲 浮空按钮移到顶部导航栏位置，内容占位相应减小（docs / 笔记阅读 / 笔记广场 全部向上补齐） */
body.immersive .mobile-header-sub {
  top: 10px;
}
body.immersive .docs-layout,
body.immersive .reader-page,
body.immersive .square-page {
  padding-top: 52px !important;
}
/* 移动端聊天页：进入具体会话时隐藏顶部导航栏，全屏聊天（QQ 式） */
@media (max-width: 900px) {
  body.chatting .kb-navbar {
    display: none !important;
  }
}
/* 移动端编辑页：页面自带「← 返回」，隐藏顶部导航栏，顶部更精简 */
@media (max-width: 860px) {
  body.editing .kb-navbar {
    display: none !important;
  }
}
/* 移动端 docs 菜单抽屉 + 大纲浮层：毛玻璃半透明（两者都 teleport 到 body，需全局规则） */
@media (max-width: 860px) {
  body .el-drawer.mobile-menu-drawer {
    --el-drawer-bg-color: color-mix(in srgb, var(--bg-soft) 80%, transparent) !important;
    background: color-mix(in srgb, var(--bg-soft) 80%, transparent) !important;
    backdrop-filter: blur(16px);
    -webkit-backdrop-filter: blur(16px);
  }
  .outline-popover {
    background: color-mix(in srgb, var(--bg-soft) 82%, transparent) !important;
    backdrop-filter: blur(16px);
    -webkit-backdrop-filter: blur(16px);
  }
}
body.immersive {
  background: var(--bg);
}
/* 沉浸按钮：无背景纯图标（maximize 线条图标），hover 提示用站内统一 data-tip 气泡（0.5s 向下浮现）；位置由各页面 scoped 指定：阅览室左侧、笔记页右侧 */
.immersive-btn {
  display: inline-flex; align-items: center; justify-content: center;
  background: transparent; border: none; color: var(--text2);
  font-size: 18px; line-height: 1; cursor: pointer; padding: 6px;
  transition: color .2s;
}
.immersive-btn .app-ic { width: 18px; height: 18px; }
.immersive-btn:hover { color: var(--brand-1); }

/* 手绘删除确认弹窗（DoodleBall） */
.el-message-box.zhy-doodle-confirm {
  border-radius: var(--r-lg);
  padding: var(--sp-6);
  width: min(390px, calc(100vw - 32px));
  border: 1px solid var(--border);
  background: var(--bg-soft);
  box-shadow: 0 18px 50px rgba(0, 0, 0, .18);
}
.zhy-doodle-confirm .el-message-box__title {
  font-size: 15.5px;
  font-weight: var(--fw-bold);
  color: var(--text1);
  display: flex;
  align-items: center;
  gap: var(--sp-2);
}
/* 涂鸦删除确认框：标题前的 emoji 已去掉（CSS 伪元素放不进 AppIcon，标题本身足够） */
.zhy-doodle-confirm .el-message-box__title::before { content: none; }
.zhy-doodle-confirm .el-message-box__content {
  color: var(--text2);
  font-size: 13.5px;
  line-height: 1.75;
  margin-top: var(--sp-2);
}
.zhy-doodle-confirm .el-message-box__btns {
  margin-top: 20px;
  display: flex;
  justify-content: flex-end;
  gap: 10px;
}
.zhy-doodle-confirm .el-message-box__btns .el-button--primary {
  background: linear-gradient(120deg, #ef4444, #dc2626);
  border: none;
  border-radius: 999px;
  padding: 9px var(--sp-6);
  font-weight: var(--fw-semi);
}
.zhy-doodle-confirm .el-message-box__btns .el-button--primary:hover { filter: brightness(1.1); }
.zhy-doodle-confirm .el-message-box__btns .el-button--default {
  border-radius: 999px;
  padding: 9px var(--sp-6);
  border: 1px solid var(--border);
  background: var(--btn-bg);
  color: var(--text2);
}

/* ── 全局小确认框（utils/confirm.js + zhiyu-confirm）：居中一句话，不做大弹窗 ── */
.el-message-box.zhiyu-confirm {
  border-radius: var(--r-lg);
  padding: var(--sp-6);
  width: min(360px, calc(100vw - 32px));
  border: 1px solid var(--border);
  background: var(--bg-soft);
  box-shadow: 0 18px 50px rgba(0, 0, 0, .18);
}
.zhiyu-confirm .el-message-box__title {
  font-size: 15.5px;
  font-weight: var(--fw-bold);
  color: var(--text1);
}
.zhiyu-confirm .el-message-box__content {
  color: var(--text2);
  font-size: 13.5px;
  line-height: 1.75;
  margin-top: var(--sp-2);
}
.zhiyu-confirm .el-message-box__btns {
  margin-top: 20px;
  display: flex;
  justify-content: flex-end;
  gap: 10px;
}
.zhiyu-confirm .el-message-box__btns .el-button {
  border-radius: 999px;
  padding: 9px var(--sp-6);
  font-weight: var(--fw-semi);
}
.zhiyu-confirm .el-message-box__btns .el-button--default {
  border: 1px solid var(--border);
  background: var(--btn-bg);
  color: var(--text2);
}

/* ── 项目定制 toast（ElMessage + zhiyu-toast）：视觉中心浮现
   （yao 2026-12-30 提示不贴边），暖纸底 + 铜色字 ── */
.el-message.zhiyu-toast {
  top: 50% !important;
  transform: translate(-50%, -50%);
  max-width: min(420px, calc(100vw - 48px));
  text-align: center;
  background: var(--bg-soft);
  border: 1px solid var(--border);
  border-radius: 999px;
  box-shadow: 0 10px 28px rgba(60, 42, 20, .18);
  padding: 11px 18px;
}
.el-message.zhiyu-toast .el-message__content {
  color: var(--text1);
  font-size: 14px;
  font-weight: var(--fw-semi);
}
.el-message.zhiyu-toast .el-message__icon { font-size: 17px; }
.el-message--success.zhiyu-toast .el-message__icon { color: var(--brand-1); }
.el-message--error.zhiyu-toast .el-message__icon { color: #b4442c; }
.el-message--warning.zhiyu-toast .el-message__icon { color: var(--brand-1); }
.el-message--info.zhiyu-toast .el-message__icon { color: var(--text2); }


/* ═══ 全局自定义 Tooltip（替代原生 title 黑框）═══
   用法：元素加 data-tip="提示文字"，悬停显示毛玻璃风格提示框 */
[data-tip] {
  position: relative;
  z-index: 0;
}
[data-tip]:hover, [data-tip]:focus-visible {
  z-index: 99999 !important;
}
[data-tip]::after {
  content: attr(data-tip);
  position: absolute;
  top: calc(100% + 9px);
  left: 50%;
  transform: translateX(-50%) translateY(3px);
  padding: 5px 9px;
  border-radius: 9px;
  background: color-mix(in srgb, var(--bg-soft) 90%, transparent);
  backdrop-filter: blur(14px);
  -webkit-backdrop-filter: blur(14px);
  border: 1px solid var(--border);
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.22);
  color: var(--text1);
  font-size: 11.5px;
  font-weight: 500;
  letter-spacing: 0.01em;
  white-space: nowrap;
  pointer-events: none;
  opacity: 0;
  visibility: hidden;
  transition: opacity .16s ease, transform .16s ease, visibility .16s;
  transition-delay: 0s;
  z-index: 99999;
}
[data-tip]::before {
  content: '';
  position: absolute;
  top: calc(100% + 4px);
  left: 50%;
  transform: translateX(-50%);
  border: 5px solid transparent;
  border-bottom-color: var(--border);
  pointer-events: none;
  opacity: 0;
  visibility: hidden;
  transition: opacity .16s ease, visibility .16s;
  transition-delay: 0s;
  z-index: 99999;
}
/* 悬浮提示只在有鼠标的设备上出现：手机上点按会触发 :hover/:focus-visible，
   提示框会盖住按钮还关不掉，所以触屏设备一律不显示 */
@media (hover: hover) and (pointer: fine) {
  [data-tip]:hover::after,
  [data-tip]:focus-visible::after,
  [data-tip]:hover::before,
  [data-tip]:focus-visible::before {
    opacity: 1;
    visibility: visible;
    transition-delay: .5s;
  }
  [data-tip]:hover::after,
  [data-tip]:focus-visible::after {
    transform: translateX(-50%) translateY(0);
    transition-delay: .5s;
  }
}
/* 靠右边缘的按钮：提示框右对齐，避免溢出视口 */
[data-tip][data-tip-align="right"]::after {
  left: auto;
  right: 0;
  transform: translateY(3px);
}
[data-tip][data-tip-align="right"]:hover::after,
[data-tip][data-tip-align="right"]:focus-visible::after {
  transform: translateY(0);
}
[data-tip][data-tip-align="right"]::before {
  left: auto;
  right: 12px;
  transform: none;
}
/* 靠左边缘的按钮：提示框左对齐 */
[data-tip][data-tip-align="left"]::after {
  left: 0;
  transform: translateY(3px);
}
[data-tip][data-tip-align="left"]:hover::after,
[data-tip][data-tip-align="left"]:focus-visible::after {
  transform: translateY(0);
}
[data-tip][data-tip-align="left"]::before {
  left: 12px;
  transform: none;
}
</style>

<style scoped>
.page-shell {
  position: relative;
  z-index: 1;
}
/* 移动端：让开顶部 52px 固定栏；登录后底部再让开 56px 五栏
   （各页面自身已有 padding，这里只保证不会被固定栏遮住首屏）
   安全区：顶栏总高是 52px + --sat，内容区同步顶出 --sat；
   底栏总高是 54px + --sab，内容区底部同步留出 --sab */
.page-shell.is-mobile { padding-top: var(--sat); }
.page-shell.is-mobile.has-tabbar { padding-bottom: calc(56px + var(--sab)); }
.bg-fade-enter-active,
.bg-fade-leave-active {
  transition: opacity .45s ease;
}
.bg-fade-enter-from,
.bg-fade-leave-to {
  opacity: 0;
}

/* mobile390-dialog：确认/提示弹窗手机上不超宽、超高可滚可关 */
@media (max-width: 768px) {
  .el-message-box { max-width: calc(100vw - 32px); max-height: 86dvh; overflow-y: auto; }
  .el-message-box__btns .el-button { min-height: 44px; }
  .el-message { max-width: calc(100vw - 32px); }
}

</style>