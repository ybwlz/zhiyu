<!-- 移动端顶部栏：按层切换。
     官网层：品牌 + 登录/进入应用（不挂应用入口）
     应用层：AI + ✉️ 消息 + 🔔 通知（个人中心在底部「我的」） -->
<template>
  <!-- 手机软件式页面（五个主 tab：首页/阅览室/广场/消息/我 + 书房）不挂固定顶栏：
       底栏已有全部入口（消息）、首页内容里有搜索+铃铛+头像+AI、消息页自带标题+搜索，
       书房顶部留给自己的标题行；顶栏的消息图标去了消息页就是多余；官网层与应用子页保留顶栏。 -->
  <header v-if="headerVisible" ref="headerRoot" class="m-header" :class="{ 'is-app': isApp, 'header-hidden': headerHidden, 'header-transparent': headerTransparent }">
    <div class="mh-left">
      <!-- 自己主页：汉堡在顶栏最左边，和 AI/消息/铃铛同一行；别的页没有 -->
      <button v-if="isAppLayer && isOwnProfile" class="mh-burger" type="button" :aria-label="$t('打开菜单')" @click="openProfileDrawer"><AppIcon name="menu" /></button>
      <!-- 应用层：低调 AI 文字入口；官网层：品牌回首页 -->
      <router-link v-if="isAppLayer" to="/zhiyu/ai" class="mh-ai" :aria-label="$t('知屿 AI')">AI</router-link>
      <router-link v-else to="/" class="mh-brand">{{ $t('知屿') }}</router-link>
    </div>
    <div class="mh-right">
      <!-- 官网层：汉堡菜单（首页/功能/下载/使用引导/联系我们），放登录左边 -->
      <button v-if="!isAppLayer" class="mh-burger" type="button" :aria-label="$t('打开菜单')" @click.stop="siteMenuOpen = !siteMenuOpen"><AppIcon name="menu" /></button>
      <!-- 应用层且已登录：消息 + 通知 -->
      <template v-if="isAppLayer && auth.isLogin">
        <router-link to="/zhiyu/messages" class="mh-icon" :data-tip="$t('消息')" :aria-label="$t('消息')">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"
               stroke-linecap="round" stroke-linejoin="round">
            <path d="M21 11.5a8.4 8.4 0 0 1-9 8.4 9.4 9.4 0 0 1-2.8-.4L4 21l1.4-4.2A8.4 8.4 0 0 1 12 3.1a8.4 8.4 0 0 1 9 8.4Z"/>
          </svg>
          <span v-if="msgUnread > 0" class="mh-dot">{{ msgUnread > 99 ? '99+' : msgUnread }}</span>
        </router-link>
        <button class="mh-icon" :class="{ has: unread > 0 }" :aria-label="$t('消息通知')" @click="bellOpen = !bellOpen; if (bellOpen) loadNoti()">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"
               stroke-linecap="round" stroke-linejoin="round">
            <path d="M18 8a6 6 0 0 0-12 0c0 7-3 9-3 9h18s-3-2-3-9"/>
            <path d="M13.7 21a2 2 0 0 1-3.4 0"/>
          </svg>
          <span v-if="unread > 0" class="mh-dot">{{ unread > 99 ? '99+' : unread }}</span>
        </button>
      </template>
      <!-- 官网层：登录 / 头像下拉（登录页本身不显示，点了也是原地） -->
      <button v-else-if="auth.isLogin && route.path !== '/login'" type="button" class="mh-me-btn" @click="meMenuOpen = !meMenuOpen" :aria-label="$t('我的账号')">
        <img v-if="auth.user.avatar" class="mh-me-avatar" :src="auth.user.avatar" alt="avatar" />
        <span v-else class="mh-me-avatar">{{ (auth.user.nickname || auth.user.username || '?').slice(0, 1) }}</span>
      </button>
      <router-link v-else-if="!auth.isLogin && route.path !== '/login'" to="/login" class="mh-login">{{ $t('登录') }}</router-link>
    </div>

    <!-- 官网层头像下拉：名字/邮箱/进入应用/退出登录 -->
    <Transition name="mh-fade">
      <div v-if="meMenuOpen" class="mh-panel mh-me-menu" role="menu" :aria-label="$t('我的账号')" v-trap.menu="() => meMenuOpen = false">
        <div class="mh-me-head">
          <img v-if="auth.user.avatar" class="mh-me-avatar-lg" :src="auth.user.avatar" alt="" />
          <span v-else class="mh-me-avatar-lg">{{ (auth.user.nickname || auth.user.username || '?').slice(0, 1) }}</span>
          <div class="mh-me-info">
            <div class="mh-me-name">{{ auth.user.nickname || auth.user.username }}</div>
            <div class="mh-me-email">{{ auth.user.email || auth.user.username }}</div>
          </div>
        </div>
        <router-link class="mh-me-item" to="/zhiyu/learn" @click="meMenuOpen = false">{{ $t('进入应用') }}</router-link>
        <button type="button" class="mh-me-item" @click="logoutMobile">{{ $t('退出登录') }}</button>
      </div>
    </Transition>

    <!-- 通知面板 -->
    <Transition name="mh-fade">
      <div v-if="bellOpen" class="mh-panel" role="dialog" :aria-label="$t('消息通知')" v-trap.menu="() => bellOpen = false">
        <div class="mh-panel-head">
          <span>{{ $t('消息通知') }}</span>
          <button v-if="unread > 0" @click="readAll">{{ $t('全部已读') }}</button>
        </div>
        <div v-if="notiError" class="mh-panel-empty">{{ notiError }} <button class="mh-retry" @click="loadNoti">{{ $t('重试') }}</button></div>
        <div v-else-if="!notifications.length" class="mh-panel-empty">{{ $t('暂无消息') }}</div>
        <div v-for="n in notifications" :key="n.id" class="mh-panel-item" tabindex="0" role="button"
             :class="{ unread: !n.is_read }" @click="openNoti(n)" @keydown.enter.prevent.self="openNoti(n)" @keydown.space.prevent.self="openNoti(n)">
          <span class="mh-panel-text">{{ notiText(n) }}</span>
          <span class="mh-panel-time">{{ notiTime(n.created_at) }}</span>
          <span v-if="expandedNoti === n.id && notiDetail(n)" class="mh-panel-detail">{{ notiDetail(n) }}</span>
          <button type="button" class="mh-noti-del" :aria-label="$t('删除这条通知')" @click.stop="delNoti(n)">✕</button>
        </div>
        <button type="button" class="mh-noti-all" @click="bellOpen = false; router.push('/zhiyu/notifications')">{{ $t('查看全部 · 分类整理') }}</button>
      </div>
    </Transition>

    <!-- 官网导航菜单（移动端官网：首页/功能/下载/使用引导/联系我们 + 主题） -->
    <Transition name="mh-fade">
      <div v-if="siteMenuOpen" class="mh-panel mh-site-menu" v-trap.menu="() => siteMenuOpen = false">
        <router-link v-for="l in siteLinks" :key="l.to" class="mh-site-link" :class="{ on: route.path === l.to }" :to="l.to" @click="siteMenuOpen = false">{{ $t(l.label) }}</router-link>
        <div class="mh-site-sep"></div>
        <div class="mh-site-theme-label">{{ $t('主题') }}</div>
        <div class="mh-site-themes">
          <button v-for="t in THEMES" :key="t.id" type="button" class="mh-site-theme" :class="{ on: themeState.id === t.id }" @click="pickTheme(t.id)">{{ $t(t.short) }}</button>
        </div>
      </div>
    </Transition>
  </header>
</template>

<script setup>
import { ref, watch, onMounted, onUnmounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import api from '@/utils/api.js'
import AppIcon from '@/design/AppIcon.vue'
import { useAuthStore } from '@/stores/auth.js'
import { isDesktopApp } from '@/utils/env.js'
import { applyTheme, themeState, THEMES } from '@/design/theme.js'
import { computed } from 'vue'
import { notiText, notiTime, notiDetail, notiTarget } from '@/utils/notiText.js'
import { t } from '@/i18n/index.js'

const auth = useAuthStore()
const route = useRoute()
const router = useRouter()
// 只在桌面端留 140px 窗口按钮区：WindowControls 只在 Electron UA 下渲染；
// 之前用 isAppShell()（桌面+安卓都真），安卓上根本没有窗口按钮，顶栏右侧白白空出 140px 死区。
const isApp = isDesktopApp()
const isAppLayer = computed(() => route.path === '/zhiyu' || route.path.startsWith('/zhiyu/'))
// 只在自己主页（/zhiyu/user/:key 且 key 是本人）才在顶栏最左边放汉堡；
// /zhiyu/user/favorites、/zhiyu/user/stats 是静态路由、params.key 为空，不会误判；别人主页也没有
const isOwnProfile = computed(() => {
  if (!auth.isLogin || !auth.user) return false
  const k = route.params.key
  if (!k) return false
  return String(k) === String(auth.user.public_id || '') || String(k) === String(auth.user.id || '')
})
// 主 tab 页 + 书房不渲染顶栏：首页 /zhiyu/learn、阅览室 /zhiyu/docs、广场 /zhiyu/notes、
// 消息 /zhiyu/messages、我的 /zhiyu/user/*（含收藏/统计子页，底栏已把它们算进「我」）、
// 书房 /zhiyu/admin（手机软件式工作台，顶部留给自己的标题行，不挂全局顶栏）。
// 官网层（非 /zhiyu/ 路由）与应用子页（设置/好友/关注等）保留顶栏。
const APP_TAB_PATHS = ['/zhiyu/learn', '/zhiyu/docs', '/zhiyu/notes', '/zhiyu/messages', '/zhiyu/admin']
const isAppTab = computed(() => {
  if (!isAppLayer.value) return false
  if (APP_TAB_PATHS.includes(route.path)) return true
  return route.path.startsWith('/zhiyu/user/')
})
const headerVisible = computed(() => !isAppTab.value)
// 汉堡点开 Profile 的抽屉：Profile 监听这个全局事件（采集同款写法）
const openProfileDrawer = () => window.dispatchEvent(new CustomEvent('zhiyu:open-profile-drawer'))

const bellOpen = ref(false)
// 官网层头像下拉（轻量账号菜单：名字/邮箱/进入应用/退出登录；跟桌面 NavBar 同款，不是应用内设置页）
const meMenuOpen = ref(false)
const logoutMobile = async () => {
  meMenuOpen.value = false
  await auth.logout()
  if (route.path.startsWith('/zhiyu/')) router.push('/')
}
// 官网层汉堡菜单：首页/功能/下载/使用引导/联系我们（跟桌面 NavBar 的官网导航一致）
const siteMenuOpen = ref(false)
const siteLinks = [
  { to: '/', label: '首页' },
  { to: '/features', label: '功能' },
  { to: '/download', label: '下载' },
  { to: '/guide', label: '使用引导' },
  { to: '/contact', label: '联系我们' },
]
// 官网层主题切换（移动端官网没有设置页，汉堡菜单是唯一的主题入口；点后不收菜单，方便连着试几个风格）
const pickTheme = (id) => { if (id !== themeState.id) applyTheme(id) }
const unread = ref(0)
const msgUnread = ref(0)
const notifications = ref([])

const notiError = ref('')
async function loadNoti() {
  if (!auth.isLogin) return
  try {
    const res = await api.get('/notifications')
    notifications.value = res.data.list || []
    unread.value = res.data.unread || 0
    notiError.value = ''
  } catch (e) { notiError.value = t('通知没加载出来，点重试看看。') }
}

async function readAll() {
  try { await api.post('/notifications/read') } catch (e) { notiError.value = t('全部已读没成功，通知还在，可以重试。'); return }
  unread.value = 0
  notifications.value.forEach(n => (n.is_read = 1))
}

const expandedNoti = ref(null)
async function delNoti(n) {
  try { await api.delete('/notifications/' + n.id) } catch (e) { notiError.value = t('这条通知没删掉，可以重试。'); return }
  notifications.value = notifications.value.filter(x => x.id !== n.id)
  if (!n.is_read) unread.value = Math.max(0, unread.value - 1)
}
async function openNoti(n) {
  if (!n.is_read) {
    try { await api.post('/notifications/read', { id: n.id }); n.is_read = 1; unread.value = Math.max(0, unread.value - 1) } catch (e) { /* 标已读失败不挡跳转，下次拉列表会纠正 */ }
  }
  if (n.type === 'admin_notice' || n.type === 'admin_coins' || n.type === 'redeem' || n.type === 'digest') {
    expandedNoti.value = expandedNoti.value === n.id ? null : n.id
    return
  }
    const target = notiTarget(n)
  if (!target) { notiError.value = t('这条通知对应的内容已经不在了，没法打开了。'); return }
  bellOpen.value = false
  router.push(target)
}

let timer = null
const headerRoot = ref(null)

// 与桌面 NavBar 同款收起逻辑：点击面板外 / 页面滚动 / 切页都自动收起
const onOutside = (e) => {
  if (headerRoot.value && !headerRoot.value.contains(e.target)) { bellOpen.value = false; siteMenuOpen.value = false; meMenuOpen.value = false }
}
const onWheel = (e) => {
  if (headerRoot.value && headerRoot.value.contains(e.target)) return
  bellOpen.value = false; siteMenuOpen.value = false; meMenuOpen.value = false
}
const onScroll = () => { bellOpen.value = false; siteMenuOpen.value = false; meMenuOpen.value = false }

// 移动端顶栏滚动渐隐渐现（跟桌面 NavBar 同款）：只在官网层启用，
// 下滑超过 80px 后滑出隐藏，上滑立即滑回，回顶部时一定在；应用子页顶栏常驻
const headerHidden = ref(false)
let lastScrollY = 0
// 官网层顶部透明（yao 2026-12-01）：滚到顶时背景透明，下滑后恢复实底；
// 只在官网层启用，应用子页顶栏常驻实底；菜单打开时也恢复实底（保证按钮可读）
const scrollYRef = ref(0)
const headerTransparent = computed(() => !isAppLayer.value && scrollYRef.value <= 8 && !siteMenuOpen.value && !meMenuOpen.value && !bellOpen.value)
const onScrollHide = () => {
  if (isAppLayer.value) { headerHidden.value = false; lastScrollY = window.scrollY || 0; scrollYRef.value = window.scrollY || 0; return }
  const y = window.scrollY || 0
  scrollYRef.value = y
  if (y <= 0) headerHidden.value = false
  else if (y > lastScrollY && y > 80) {
    headerHidden.value = true
    siteMenuOpen.value = false
    meMenuOpen.value = false
    bellOpen.value = false
  } else if (y < lastScrollY) headerHidden.value = false
  lastScrollY = y
}

onMounted(() => {
  document.addEventListener('click', onOutside)
  document.addEventListener('wheel', onWheel, { passive: true })
  window.addEventListener('scroll', onScroll, { passive: true })
  window.addEventListener('scroll', onScrollHide, { passive: true })
  if (!auth.isLogin) return
  loadNoti()
  // 与 NavBar 一致的 60 秒轮询；移动端顶部栏独立挂载，需要自己拉一次
  timer = setInterval(loadNoti, 60000)
})
onUnmounted(() => {
  document.removeEventListener('click', onOutside)
  document.removeEventListener('wheel', onWheel)
  window.removeEventListener('scroll', onScroll)
  window.removeEventListener('scroll', onScrollHide)
  if (timer) clearInterval(timer)
})
watch(() => route.fullPath, () => { bellOpen.value = false; siteMenuOpen.value = false; meMenuOpen.value = false; headerHidden.value = false; lastScrollY = window.scrollY || 0 })
</script>

<style scoped>
/* 顶栏：固定置顶，高度 52px；手机端用实底、不毛玻璃——Android WebView 里
   fixed + backdrop-filter 滚动时会重绘抖动（顶栏“晃”），实底最稳。
   安全区：Tauri 安卓 WebView 延伸到状态栏下，顶栏用 --sat 把内容顶出状态栏
   （border-box：总高 52px + sat，内容区仍是 52px，图标垂直居中不变）
   猛滑钉死：fixed 层在安卓 WebView 猛滑时靠主线程重绘会滞后/跳动（顶栏跟着内容晃），
   translateZ(0) + will-change 把顶栏提到独立合成层，上下猛滑也钉死在视口顶部。 */
.m-header {
  position: fixed;
  top: 0; left: 0; right: 0;
  height: calc(52px + var(--sat));
  box-sizing: border-box;
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: var(--sat) 14px 0;
  z-index: 120;
  background: var(--bg);
  border-bottom: 1px solid var(--hairline, var(--border));
  transform: translateZ(0);
  will-change: transform;
  backface-visibility: hidden;
  transition: transform .28s ease, background-color .25s ease, border-color .25s ease;
}
/* 官网层滚动渐隐：下滑滑出、上滑滑回（跟桌面 NavBar 同款） */
.m-header.header-hidden { transform: translateZ(0) translateY(-110%); }
/* 官网层顶部透明（yao 2026-12-01）：滚到顶时背景透明，下滑后恢复实底；
   不用 backdrop-filter（安卓 WebView 会卡顿），只靠透明 + 实底切换。
   文字用主题色（--text1/--brand-1），官网各页已跟主题走（site.css），
   所以透明时文字落在同主题的页面底色上，可读。 */
.m-header.header-transparent { background: transparent; border-bottom-color: transparent; }
/* 桌面客户端：顶部要留出拖拽区（与 WindowControls 共存） */
.m-header.is-app { padding-right: 140px; }

.mh-left { display: flex; align-items: center; gap: 10px; }
/* 自己主页的顶栏汉堡：和 AI 胶囊同一行，最左边；触屏点按区垫到 44px */
.mh-burger {
  width: 40px; height: 40px;
  display: inline-flex; align-items: center; justify-content: center;
  border: none; background: transparent; color: var(--text1); cursor: pointer; padding: 0;
}
.mh-burger .app-ic { width: 22px; height: 22px; }
.mh-burger:active { transform: scale(.92); }
@media (hover: none) and (pointer: coarse) {
  .mh-burger { width: 44px; height: 44px; }
}

.mh-brand {
  font-size: var(--fs-lg);
  font-weight: var(--fw-xbold);
  letter-spacing: .5px;
  color: var(--text1);
  text-decoration: none;
}
/* 左上角 AI 入口：低调文字胶囊，不抢视线 */
.mh-ai {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  height: 28px;
  padding: 0 var(--sp-3);
  border-radius: 999px;
  font-size: var(--fs-sm);
  font-weight: var(--fw-bold);
  letter-spacing: .5px;
  color: var(--text1);
  text-decoration: none;
  border: 1px solid var(--border);
  background: color-mix(in srgb, var(--card-bg) 70%, transparent);
  transition: border-color .16s ease, transform .16s ease;
}
.mh-ai:active { transform: scale(.96); }
.mh-ai:hover { border-color: color-mix(in srgb, var(--brand-1) 40%, var(--border)); }
.mh-right { display: flex; align-items: center; gap: 6px; }

.mh-icon {
  position: relative;
  width: 40px; height: 40px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border: none;
  background: transparent;
  color: var(--text2);
  cursor: pointer;
  padding: 0;
  text-decoration: none;
  transition: color .18s ease, transform .18s ease;
}
.mh-icon:active { transform: scale(.92); }
.mh-icon svg { width: 19px; height: 19px; }
.mh-icon:hover, .mh-icon.has { color: var(--text1); }
/* 触摸目标 ≥44px（审计 P1-27）：触屏上图标点按区垫到 44×44，视觉图标仍是 19px，只放大透明区域 */
@media (hover: none) and (pointer: coarse) {
  .mh-icon { width: 44px; height: 44px; }
}

.mh-dot {
  position: absolute;
  top: -2px; right: -4px;
  min-width: 15px; height: 15px;
  padding: 0 var(--sp-1);
  border-radius: var(--r-sm);
  background: var(--danger, #e5484d);
  color: #fff;
  font-size: 9px;
  line-height: 15px;
  text-align: center;
  font-weight: var(--fw-bold);
}

.mh-login {
  font-size: var(--fs-md);
  font-weight: var(--fw-bold);
  color: #fff;
  background: var(--brand-1, #3b82f6);
  padding: 6px 14px;
  border-radius: 999px;
  text-decoration: none;
}

/* 通知面板：从顶栏下方展开（顶栏总高 52px + 安全区） */
.mh-panel {
  position: absolute;
  top: calc(52px + var(--sat)); right: 10px; left: 10px;
  max-height: 60vh;
  overflow-y: auto;
  background: var(--bg-soft, #fff);
  border: 1px solid var(--border);
  border-radius: 14px;
  box-shadow: var(--shadow-1, 0 10px 30px rgba(0,0,0,.18));
  padding: 6px;
}
/* 官网导航菜单：跟通知面板同款位置，但收窄、右对齐（下拉菜单，不是通栏） */
.mh-site-menu { left: auto; width: 200px; }
.mh-site-link {
  display: block;
  padding: var(--sp-3) 14px;
  border-radius: 10px;
  font-size: 14px;
  color: var(--text1);
  text-decoration: none;
}
.mh-site-link:active { background: color-mix(in srgb, var(--brand-1) 8%, transparent); }
.mh-site-link.on { color: var(--brand-1); font-weight: var(--fw-bold); }
/* 菜单里的主题切换：2×2 小按钮，当前主题铜棕加粗 */
.mh-site-sep { height: 1px; background: var(--border); margin: 6px var(--sp-1); }
.mh-site-theme-label { font-size: var(--fs-xs); color: var(--text2); padding: 6px 14px var(--sp-1); letter-spacing: 1px; }
.mh-site-themes { display: grid; grid-template-columns: 1fr 1fr; gap: 6px; padding: 0 6px 6px; }
.mh-site-theme {
  border: 1px solid var(--border);
  background: transparent;
  color: var(--text1);
  font-size: var(--fs-md);
  padding: 9px 0;
  border-radius: 10px;
  cursor: pointer;
}
.mh-site-theme:active { background: color-mix(in srgb, var(--brand-1) 8%, transparent); }
.mh-site-theme.on { color: var(--brand-1); font-weight: var(--fw-bold); border-color: var(--brand-1); }
/* 官网层头像：32px 圆头像按钮（登录后顶栏显示，点开下拉） */
.mh-me-btn { border: none; background: transparent; padding: 0; cursor: pointer; display: flex; align-items: center; }
.mh-me-avatar {
  width: 32px; height: 32px; border-radius: 50%;
  display: flex; align-items: center; justify-content: center;
  background: var(--brand-1); color: #fff; font-size: 14px; font-weight: var(--fw-bold);
  object-fit: cover;
}
.mh-me-menu { left: auto; width: 248px; }
.mh-me-head { display: flex; align-items: center; gap: 10px; padding: 10px 6px var(--sp-3); border-bottom: 1px solid var(--border); margin-bottom: var(--sp-1); }
.mh-me-avatar-lg {
  width: 40px; height: 40px; border-radius: 50%; flex-shrink: 0;
  display: flex; align-items: center; justify-content: center;
  background: var(--brand-1); color: #fff; font-size: 17px; font-weight: var(--fw-bold);
  object-fit: cover;
}
.mh-me-info { min-width: 0; }
.mh-me-name { font-size: 14px; font-weight: var(--fw-bold); color: var(--text1); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.mh-me-email { font-size: var(--fs-sm); color: var(--text2); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; margin-top: 2px; }
.mh-me-item {
  display: block; width: 100%; box-sizing: border-box;
  padding: 10px var(--sp-3); border-radius: 10px;
  font-size: 14px; color: var(--text1); text-decoration: none;
  background: transparent; border: none; cursor: pointer; text-align: left;
}
.mh-me-item:active { background: color-mix(in srgb, var(--brand-1) 8%, transparent); }
.mh-panel-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: var(--sp-2) 10px;
  font-size: var(--fs-md);
  font-weight: var(--fw-bold);
  color: var(--text1);
}
.mh-panel-head button {
  border: none; background: transparent;
  color: var(--brand-1, #3b82f6);
  font-size: var(--fs-sm); cursor: pointer;
}
.mh-panel-empty { padding: 22px 0; text-align: center; color: var(--text2); font-size: var(--fs-md); }
.mh-retry { border: 1px solid var(--border); background: transparent; color: var(--text1); border-radius: 999px; padding: 3px 12px; cursor: pointer; font-family: inherit; }
.mh-panel-detail { flex-basis: 100%; color: var(--text2); font-size: var(--fs-sm); line-height: 1.6; white-space: pre-wrap; }
.mh-panel-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 10px;
  border-radius: 10px;
  cursor: pointer;
}
.mh-panel-item:active { background: color-mix(in srgb, var(--brand-1) 8%, transparent); }
.mh-panel-item.unread { background: color-mix(in srgb, var(--brand-1) 5%, transparent); }
.mh-panel-text { font-size: var(--fs-md); color: var(--text1); }
.mh-panel-time { font-size: var(--fs-xs); color: var(--text2); flex-shrink: 0; }

.mh-fade-enter-active, .mh-fade-leave-active { transition: opacity .16s ease, transform .16s ease; }
.mh-fade-enter-from, .mh-fade-leave-to { opacity: 0; transform: translateY(-6px); }
.mh-noti-del { border: none; background: transparent; color: var(--text2); cursor: pointer; padding: 2px 6px; }
.mh-noti-all { display: block; width: 100%; border: none; border-top: 1px solid var(--border); background: transparent; color: var(--brand-1); font-weight: var(--fw-bold); font-size: var(--fs-sm); padding: 12px 0; cursor: pointer; }

/* mobile390-touch：顶栏 AI/头像/品牌触控目标够大 */
.mh-ai { min-height: 40px; min-width: 44px; }
.mh-me-btn { min-width: 44px; min-height: 44px; justify-content: center; }
.mh-brand { min-height: 44px; display: inline-flex; align-items: center; }

</style>
