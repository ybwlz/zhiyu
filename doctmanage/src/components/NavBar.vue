<!-- 全局导航栏：品牌在左、导航链接居中、右侧管理后台(同款样式) + 主题下拉；无边框无阴影 -->
<template>
  <nav ref="navBarRoot" class="kb-navbar" :aria-label="$t('主导航')" :class="{ 'nav-hidden': navHidden }">
    <div class="nav-inner">
      <button v-if="isAppShell()" type="button" class="nav-brand" @click="siteDialog = true">
        <span class="brand-mark">
          <svg viewBox="0 0 64 64" width="26" height="26" aria-hidden="true">
            <path d="M31 7 C 37 7, 39 11, 34 16
                     A 10 10 0 0 0 34 36
                     A 16 16 0 0 0 34 58
                     A 16 16 0 0 0 34 26"
                  fill="none" stroke="#fff" stroke-width="6" stroke-linecap="round" stroke-linejoin="round"/>
          </svg>
        </span>
        <span class="brand-name">{{ $t('知屿') }}</span>
      </button>
      <router-link v-else class="nav-brand" :to="isSiteLayer ? '/' : '/zhiyu/learn'">
        <span class="brand-mark">
          <svg viewBox="0 0 64 64" width="26" height="26" aria-hidden="true">
            <path d="M31 7 C 37 7, 39 11, 34 16
                     A 10 10 0 0 0 34 36
                     A 16 16 0 0 0 34 58
                     A 16 16 0 0 0 34 26"
                  fill="none" stroke="#fff" stroke-width="6" stroke-linecap="round" stroke-linejoin="round"/>
          </svg>
        </span>
        <span class="brand-name">{{ $t('知屿') }}</span>
      </router-link>

      <!-- 居中导航：按「层」切换，不按登录态。
           官网层（/、下载、引导…）永远是官网导航；
           应用层（/zhiyu/*）登录后才是学习/复习/发现。
           见 docs/移动端与官网分层设计.md §1.2 -->
      <div class="nav-links">
        <template v-if="isSiteLayer || !auth.isLogin">
          <router-link
            v-for="link in links"
            :key="link.label"
            class="nav-link"
            :class="{ active: isNavActive(link) }"
            :to="link.to"
          >{{ $t(link.label) }}</router-link>
        </template>
        <template v-else>
          <router-link v-for="link in appLinks"
            :key="link.label"
            class="nav-link"
            :class="{ active: isNavActive(link) }"
            :to="link.to"
          >{{ $t(link.label) }}</router-link>
          <router-link
            class="nav-link"
            :class="{ active: isNavActive({ to: myPath }) }"
            :to="myPath"
          >{{ $t('我的') }}</router-link>
          <router-link v-if="isManager()" to="/zhiyu/admin-panel" class="nav-link admin-entry" :class="{ active: isNavActive({ to: '/zhiyu/admin-panel' }) }">{{ $t('管理后台') }}</router-link>
        </template>
      </div>

      <div class="nav-right" :class="{ 'logged-out': !auth.isLogin }">
        <!-- 移动端汉堡菜单 -->
        <button class="nav-burger" :data-tip="$t('菜单')" :aria-label="$t('菜单')" data-tip-align="right" @click="menuOpen = !menuOpen">☰</button>
        <!-- 主题下拉：只在官网层保留（官网没有设置页，顶栏是唯一的主题入口）；
             应用层删掉——主题改在设置页里统一切换（2026-11-30 用户要求） -->
        <ThemeDropdown v-if="isSiteLayer || !auth.isLogin" />
        <!-- 应用层：消息铃铛/消息；官网层不挂应用角标 -->
        <template v-if="auth.isLogin && !isSiteLayer">
          <router-link to="/zhiyu/messages" class="msg-link" :data-tip="$t('消息')" data-tip-align="right">
            <svg class="msg-svg" viewBox="0 0 24 24" fill="currentColor"><path d="M12 3C6.5 3 2 6.9 2 11.7c0 2.6 1.3 4.9 3.4 6.5-.1 1.2-.5 2.3-1.2 3.2-.2.3 0 .6.3.6 1.9 0 3.6-.7 4.8-1.5 1 .2 1.8.3 2.7.3 5.5 0 10-3.9 10-8.7S17.5 3 12 3z"/></svg>
          </router-link>
          <div ref="bellWrap" class="bell-wrap">
            <button class="bell-btn" :class="{ has: unread > 0 }" :aria-label="$t('消息通知')" :aria-expanded="bellOpen" :data-tip="$t('消息通知')" data-tip-align="right" @click="toggleBell">
              <svg class="bell-svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M18 8a6 6 0 0 0-12 0c0 7-3 9-3 9h18s-3-2-3-9"/><path d="M13.7 21a2 2 0 0 1-3.4 0"/></svg>
              <span v-if="unread > 0" class="bell-dot">{{ unread > 99 ? '99+' : unread }}</span>
            </button>
            <Transition name="bell-panel">
              <div v-if="bellOpen" class="bell-panel" role="dialog" :aria-label="$t('消息通知')" v-trap.menu="() => bellOpen = false">
                <div class="bell-head">
                  <span class="bell-title">{{ $t('消息通知') }}</span>
                  <button v-if="unread > 0" class="bell-readall" @click="readAll">{{ $t('全部已读') }}</button>
                </div>
                <div v-if="notiError" class="bell-empty">{{ notiError }} <button class="bell-retry" @click="loadNoti">{{ $t('重试') }}</button></div>
                <div v-else-if="notifications.length === 0" class="bell-empty">{{ $t('暂无消息') }}</div>
                <div
                  v-for="n in notifications" :key="n.id"
                  class="bell-item" tabindex="0" role="button"
                  :class="{ unread: !n.is_read }"
                  @click="openNoti(n)" @keydown.enter.prevent.self="openNoti(n)" @keydown.space.prevent.self="openNoti(n)"
                  @contextmenu.prevent="delNoti(n)"
                >
                  <span class="bell-icon"><AppIcon :name="notiIcon(n.type)" /></span>
                  <span class="bell-text">{{ notiText(n) }}</span>
                  <span class="bell-time">{{ notiTime(n.created_at) }}</span>
                  <button class="bell-del" :data-tip="$t('删除')" :aria-label="$t('删除')" @click.stop="delNoti(n)">✕</button>
                  <div v-if="n.type === 'digest' && expandedDigest === n.id" class="bell-digest">{{ n.extra }}</div>
                  <div v-if="(n.type === 'admin_notice' || n.type === 'admin_coins' || n.type === 'redeem') && expandedDigest === n.id" class="bell-digest">{{ notiDetail(n) }}</div>
                </div>
                <button type="button" class="bell-all" @click="bellOpen = false; router.push('/zhiyu/notifications')">{{ $t('查看全部 · 分类整理') }}</button>
              </div>
            </Transition>
          </div>
          <router-link v-if="auth.user" class="me-link" :to="'/zhiyu/user/' + (auth.user.public_id || auth.user.id)" :data-tip="$t('个人主页')">
            <img v-if="auth.user.avatar" class="me-avatar" :src="auth.user.avatar" alt="avatar" />
            <span v-else class="me-avatar">{{ (auth.user.nickname || auth.user.username || '?').slice(0, 1) }}</span>
          </router-link>
        </template>
        <!-- 官网层右侧：未登录=登录；已登录=头像，点击开下拉（名字/邮箱/进入应用/退出登录）——
             官网的轻量账号菜单，不是应用内的设置页（2026-12-01 用户定） -->
        <template v-else-if="isSiteLayer && auth.isLogin">
          <div ref="siteMeWrap" class="site-me-wrap">
            <button type="button" class="me-link site-me-btn" @click="toggleSiteMe" :aria-expanded="siteMeOpen" :data-tip="$t('我的账号')" :aria-label="$t('我的账号')">
              <img v-if="auth.user.avatar" class="me-avatar" :src="auth.user.avatar" alt="avatar" />
              <span v-else class="me-avatar">{{ (auth.user.nickname || auth.user.username || '?').slice(0, 1) }}</span>
            </button>
            <Transition name="bell-panel">
              <div v-if="siteMeOpen" class="site-me-panel" role="menu" :aria-label="$t('我的账号')" v-trap.menu="() => siteMeOpen = false">
                <div class="site-me-head">
                  <img v-if="auth.user.avatar" class="site-me-avatar" :src="auth.user.avatar" alt="" />
                  <span v-else class="site-me-avatar">{{ (auth.user.nickname || auth.user.username || '?').slice(0, 1) }}</span>
                  <div class="site-me-info">
                    <div class="site-me-name">{{ auth.user.nickname || auth.user.username }}</div>
                    <div class="site-me-email">{{ auth.user.email || auth.user.username }}</div>
                  </div>
                </div>
                <router-link class="site-me-item" to="/zhiyu/learn" @click="siteMeOpen = false">{{ $t('进入应用') }}</router-link>
                <button type="button" class="site-me-item" @click="logoutSite">{{ $t('退出登录') }}</button>
              </div>
            </Transition>
          </div>
        </template>
        <router-link v-if="!auth.isLogin && route.path !== '/login'" class="nav-link admin-link" to="/login" active-class="active">{{ $t('登录') }}</router-link>
      </div>
    </div>
    <!-- 移动端菜单面板：官网层永远是官网项；应用层才是功能项 -->
    <Transition name="bell-panel">
      <div v-if="menuOpen" class="nav-mobile-menu" v-trap.menu="() => menuOpen = false">
        <template v-if="isSiteLayer || !auth.isLogin">
          <router-link v-for="link in links" :key="link.label" class="mm-link" :to="link.to" :class="{ active: isNavActive(link) }" @click="menuOpen = false">{{ $t(link.label) }}</router-link>
          <router-link v-if="!auth.isLogin && route.path !== '/login'" class="mm-link" to="/login" @click="menuOpen = false">{{ $t('登录') }}</router-link>
          <router-link v-else-if="auth.isLogin" class="mm-link" to="/zhiyu/learn" @click="menuOpen = false">{{ $t('进入应用') }}</router-link>
        </template>
        <template v-else>
          <router-link v-for="link in appLinks" :key="link.label" class="mm-link" :to="link.to" :class="{ active: isNavActive(link) }" @click="menuOpen = false">{{ $t(link.label) }}</router-link>
          <router-link class="mm-link" :to="myPath" :class="{ active: isNavActive({ to: myPath }) }" @click="menuOpen = false">{{ $t('我的') }}</router-link>
          <router-link v-if="isManager()" class="mm-link" to="/zhiyu/admin-panel" @click="menuOpen = false">{{ $t('管理后台') }}</router-link>
          <router-link class="mm-link" to="/zhiyu/messages" @click="menuOpen = false">{{ $t('消息') }}</router-link>
          <router-link class="mm-link" to="/zhiyu/friends" @click="menuOpen = false">{{ $t('关注') }}</router-link>
          <router-link class="mm-link" to="/zhiyu/mall" @click="menuOpen = false">{{ $t('商城') }}</router-link>
          <router-link class="mm-link" to="/zhiyu/settings" @click="menuOpen = false">{{ $t('设置') }}</router-link>
        </template>
      </div>
    </Transition>

    <!-- 客户端点 Logo：弹窗进入官网（不在壳内打开营销页） -->
    <div v-if="siteDialog" class="site-dialog-mask" @click.self="siteDialog = false">
      <div class="site-dialog" role="dialog" aria-modal="true" :aria-label="$t('打开知屿官网')" v-trap="() => siteDialog = false">
        <h3>{{ $t('打开知屿官网？') }}</h3>
        <p>{{ $t('将在系统浏览器中打开 www.zhiyur.cn') }}</p>
        <div class="site-dialog-actions">
          <button type="button" class="sd-btn" @click="siteDialog = false">{{ $t('取消') }}</button>
          <button type="button" class="sd-btn primary" @click="openSite">{{ $t('打开官网') }}</button>
        </div>
      </div>
    </div>
  </nav>
</template>

<script setup>
import ThemeDropdown from '@/components/ThemeDropdown.vue'
import { openExternal } from '@/utils/openExternal.js'
import AppIcon from '@/design/AppIcon.vue'
import { ref, computed, watch, onMounted, onBeforeUnmount } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '@/stores/auth.js'
import { isSitePath, isAppShell } from '@/utils/env.js'

import api from '@/utils/api.js'
import { notiText, notiDetail, notiIcon, notiTime, notiTarget } from '@/utils/notiText.js'
import { t } from '@/i18n/index.js'

const auth = useAuthStore()
const route = useRoute()
const router = useRouter()
const siteDialog = ref(false)
const openSite = () => {
  siteDialog.value = false
  // 桌面端必须走 Rust open_external（系统浏览器）：window.open 在 WebView2 里
  // 静默失败，之前“打开官网”点不动就是这个原因；网页版走新标签页。
  openExternal('https://www.zhiyur.cn/')
}

// 导航高亮：vue-router 内置 active 要求 name 相等，带参数子路由（如 /docs/:key）会让父入口（/docs）不亮。
// 改为按路径匹配：exact 项（首页）精确匹配，其余前缀匹配。
const isNavActive = (link) => {
  const p = route.path
  const raw = link.to
  const toPath = typeof raw === 'string' ? raw : (raw?.path || '')
  const toHash = typeof raw === 'object' ? (raw?.hash || '') : (toPath.includes('#') ? '#' + toPath.split('#')[1] : '')
  if (toHash) return p === (toPath.split('#')[0] || '/') && route.hash === toHash
  if (link.exact) return p === toPath && !route.hash
  const to = String(toPath).replace(/\/$/, '')
  return p === to || p.startsWith(to + '/')
}

const bellOpen = ref(false)
const menuOpen = ref(false)

// ── 官网层头像下拉（轻量账号菜单：名字/邮箱/进入应用/退出登录；不是应用内设置页） ──
const siteMeOpen = ref(false)
const siteMeWrap = ref(null)
const toggleSiteMe = () => { siteMeOpen.value = !siteMeOpen.value }
const logoutSite = async () => {
  siteMeOpen.value = false
  await auth.logout()
  if (route.path.startsWith('/zhiyu/')) router.push('/')
}

// ── 易收起：点击外部 / 滚轮滚动时自动收起所有下拉（与主题下拉同款逻辑） ──
const bellWrap = ref(null)
const navBarRoot = ref(null)
const onAnyOutside = (e) => {
  if (navBarRoot.value && !navBarRoot.value.contains(e.target)) {
    bellOpen.value = false
    menuOpen.value = false
    siteMeOpen.value = false
    return
  }
  if (bellWrap.value && !bellWrap.value.contains(e.target) && !e.target.closest('.bell-btn')) bellOpen.value = false
  if (siteMeWrap.value && !siteMeWrap.value.contains(e.target)) siteMeOpen.value = false
  if (!e.target.closest('.nav-burger') && !e.target.closest('.nav-mobile-menu')) menuOpen.value = false
}
const onAnyWheel = (e) => {
  // 面板/导航内部滚动（通知列表、移动菜单）不收起，仅页面其他区域滚动时收起
  const t = e.target
  if (bellWrap.value && bellWrap.value.contains(t)) return
  if (siteMeWrap.value && siteMeWrap.value.contains(t)) return
  if (navBarRoot.value && navBarRoot.value.contains(t)) return
  bellOpen.value = false
  menuOpen.value = false
  siteMeOpen.value = false
}
const unread = ref(0)
const notifications = ref([])

const notiError = ref('')
const loadNoti = async () => {
  if (!auth.isLogin) return
  try {
    const res = await api.get('/notifications')
    notifications.value = res.data.list || []
    unread.value = res.data.unread || 0
    notiError.value = ''
  } catch (e) { notiError.value = t('通知没加载出来，点重试看看。') }
}
const toggleBell = async () => {
  bellOpen.value = !bellOpen.value
  if (bellOpen.value) loadNoti()
}
const readAll = async () => {
  try { await api.post('/notifications/read') } catch (e) { notiError.value = t('全部已读没成功，通知还在，可以重试。'); return }
  unread.value = 0
  notifications.value.forEach(n => (n.is_read = 1))
}
const expandedDigest = ref(null)
const delNoti = async (n) => {
  try { await api.delete('/notifications/' + n.id) } catch (e) { notiError.value = t('这条通知没删掉，可以重试。'); return }
  notifications.value = notifications.value.filter(x => x.id !== n.id)
  if (!n.is_read) unread.value = Math.max(0, unread.value - 1)
}
const openNoti = async (n) => {
  if (!n.is_read) {
    try { await api.post('/notifications/read', { id: n.id }) } catch (e) { /* 忽略 */ }
    n.is_read = 1
    unread.value = Math.max(0, unread.value - 1)
  }
  // 每日摘要 / 系统通知 / 站长发币 / 兑换码：面板内展开文字，不跳转
  if (n.type === 'digest' || n.type === 'admin_notice' || n.type === 'admin_coins' || n.type === 'redeem') {
    expandedDigest.value = expandedDigest.value === n.id ? null : n.id
    return
  }
    const target = notiTarget(n)
  if (!target) { notiError.value = t('这条通知对应的内容已经不在了，没法打开了。'); return }
  bellOpen.value = false
  router.push(target)
}
// 登录后定时刷新未读数（60s）
let notiTimer = null
onMounted(() => { loadNoti(); notiTimer = setInterval(loadNoti, 60000) })
// 登录态就绪/变化后立即加载未读数（onMounted 时 auth 可能尚未初始化完成）
watch(() => auth.isLogin, (v) => { if (v) loadNoti() }, { immediate: true })
onMounted(() => {
  document.addEventListener('click', onAnyOutside)
  document.addEventListener('wheel', onAnyWheel, { passive: true })
})
onBeforeUnmount(() => clearInterval(notiTimer))
onBeforeUnmount(() => {
  document.removeEventListener('click', onAnyOutside)
  document.removeEventListener('wheel', onAnyWheel)
})

// ── 导航按「层」切换，不按登录态 ──
// 官网层顶栏只留招呼新访客的入口（首页/功能/下载/使用引导/联系我们），
// 更新日志不在顶栏，入口在官网页脚与联系页侧栏；
// 应用层顶栏只留应用入口（工作台/阅览室/笔记广场/书房/我的），
// 修改记录不在顶栏，入口在工作台卡片里（/zhiyu/activity 路由本身保留）。
// 见 docs/移动端与官网分层设计.md §1.2
const isSiteLayer = computed(() => isSitePath(route.path))

// ── 官网层顶栏滚动渐隐渐现（任务20）：只在官网层启用 ──
// NavBar 也在应用层复用（App.vue:181），应用层顶栏常驻、不参与渐隐。
// 官网层：下滑超过 80px 后滑出隐藏，上滑立即滑回，回顶部时一定在。
// 用 transform + opacity 过渡，不用 display 跳变。
const navHidden = ref(false)
let lastScrollY = 0
const onScrollHide = () => {
  if (!isSiteLayer.value) { navHidden.value = false; lastScrollY = window.scrollY || 0; return }
  const y = window.scrollY || 0
  if (y <= 0) navHidden.value = false
  else if (y > lastScrollY && y > 80) {
    navHidden.value = true
    menuOpen.value = false
    bellOpen.value = false
  } else if (y < lastScrollY) navHidden.value = false
  lastScrollY = y
}
onMounted(() => {
  window.addEventListener('scroll', onScrollHide, { passive: true })
})
onBeforeUnmount(() => {
  window.removeEventListener('scroll', onScrollHide)
})
// 切页 / 进出官网层时复位：顶栏回到可见，滚动基准清零
watch(() => route.path, () => { navHidden.value = false; lastScrollY = window.scrollY || 0 })
watch(isSiteLayer, (v) => { if (!v) navHidden.value = false })

const links = [
  { to: '/', label: '首页', exact: true },
  { to: '/features', label: '功能' },
  { to: '/download', label: '下载' },
  { to: '/guide', label: '使用引导' },
  { to: '/contact', label: '联系我们' },
]

const appLinks = [
  { to: '/zhiyu/learn', label: '工作台' },
  { to: '/zhiyu/docs', label: '阅览室' },
  { to: '/zhiyu/notes', label: '笔记广场' },
  { to: '/zhiyu/admin', label: '书房' },
]

// 「我的」= 自己的主页（沿用已有 /user/:key，不另造个人中心页）
const myPath = computed(() => {
  const key = auth.user?.public_id || auth.user?.id
  return key ? '/zhiyu/user/' + key : '/login'
})
const isMyPage = computed(() => route.path.startsWith('/zhiyu/user/'))

// 管理后台入口（站长/辅助管理员可见，与书房链接同款样式）
const isManager = () => auth.isLogin && ['admin', 'moderator'].includes(auth.user?.role)
</script>

<style scoped>
.kb-navbar {
  position: fixed;
  top: 0;
  left: 0;
  right: 0;
  z-index: 100;
  /* 柔和底：跟主题走的均匀半透明底 + 一根细分隔线。
     之前是顶部 72% → 底部 8% 的渐变，星空主题下深蓝底盖在浅色页上，
     像一块深色板压在页面上（“背景遮蔽”）；均匀底没有那条渐隐的边。 */
  background: color-mix(in srgb, var(--bg) 88%, transparent);
  border-bottom: 1px solid var(--border);
  transition: transform .25s ease, opacity .25s ease;
}
/* 官网层滚动渐隐：下滑滑出、上滑滑回（transform + opacity，不用 display 跳变） */
.kb-navbar.nav-hidden {
  transform: translateY(-100%);
  opacity: 0;
  pointer-events: none;
}
.nav-inner {
  max-width: var(--layout-max-width);
  margin: 0 auto;
  padding: 0 var(--layout-padding);
  height: 60px;
  display: flex;
  align-items: center;
  gap: var(--sp-4);
}
.nav-brand {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
  text-decoration: none;
  color: var(--text1);
  font-weight: var(--fw-bold);
  font-size: 17px;
  flex-shrink: 0;
  border: none;
  background: none;
  padding: 0;
  cursor: pointer;
  font-family: var(--font-display);
  letter-spacing: .06em;
}
.site-dialog-mask {
  position: fixed;
  inset: 0;
  z-index: 9999;
  background: rgba(0, 0, 0, .45);
  display: flex;
  align-items: center;
  justify-content: center;
}
.site-dialog {
  width: min(360px, 92vw);
  border-radius: var(--r-lg);
  padding: 22px 20px 18px;
  background: var(--card-bg);
  border: 1px solid var(--border);
  box-shadow: 0 20px 50px rgba(0, 0, 0, .2);
}
.site-dialog h3 { margin: 0 0 var(--sp-2); font-size: var(--fs-lg); }
.site-dialog p { margin: 0 0 18px; font-size: var(--fs-md); color: var(--text2); line-height: 1.6; }
.site-dialog-actions { display: flex; justify-content: flex-end; gap: 10px; }
.sd-btn {
  border-radius: 999px;
  padding: var(--sp-2) var(--sp-4);
  font-size: var(--fs-md);
  border: 1px solid var(--border);
  background: transparent;
  color: var(--text1);
  cursor: pointer;
}
.sd-btn.primary {
  border: none;
  color: #fff;
  background: linear-gradient(120deg, var(--brand-1), var(--brand-2));
  font-weight: var(--fw-semi);
}
.brand-mark {
  width: 30px;
  height: 30px;
  border-radius: 10px;
  background: linear-gradient(135deg, var(--brand-1), var(--brand-2));
  color: #fff;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: var(--fs-base);
  box-shadow: 0 4px 14px color-mix(in srgb, var(--brand-1) 45%, transparent);
}

/* 居中导航 */
.nav-links {
  flex: 1;
  display: flex;
  justify-content: center;
  align-items: center;
  gap: var(--sp-1);
}

/* 链接统一样式：文字 + hover 高亮 + 当前页渐变下划线 */
.nav-link {
  position: relative;
  font-size: 13.5px;
  font-weight: 500;
  color: var(--text2);
  text-decoration: none;
  padding: var(--sp-2) 14px;
  border-radius: 10px;
  white-space: nowrap;
  transition: color .25s, background .25s;
}
.nav-link:hover {
  color: var(--text1);
  background: color-mix(in srgb, var(--text1) 7%, transparent);
}
.nav-link.active {
  color: var(--text1);
  font-weight: var(--fw-semi);
}
.nav-link.active::after {
  content: '';
  position: absolute;
  left: 14px;
  right: 14px;
  bottom: 5px;
  height: 2.5px;
  border-radius: 3px;
  background: linear-gradient(90deg, var(--brand-1), var(--brand-2));
}

.nav-right {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-shrink: 0;
}
/* 管理后台与导航链接同款（模组颜色） */
.admin-link {
  font-weight: 500;
}

.bell-wrap { position: relative; }
.msg-link {
  position: relative;
  width: 32px; height: 32px;
  border-radius: 50%;
  background: var(--btn-bg);
  border: 1px solid var(--border);
  color: var(--text2);
  display: inline-flex; align-items: center; justify-content: center;
  transition: transform .2s, color .2s, border-color .2s;
  text-decoration: none;
}
.msg-link:hover { transform: scale(1.1); color: var(--brand-1); border-color: color-mix(in srgb, var(--brand-1) 50%, transparent); }
.msg-svg { width: 17px; height: 17px; }
.bell-btn {
  position: relative;
  width: 32px; height: 32px;
  border: none; border-radius: 50%;
  background: var(--btn-bg);
  border: 1px solid var(--border);
  font-size: var(--fs-base); cursor: pointer;
  display: inline-flex; align-items: center; justify-content: center;
  transition: transform .2s;
}
.bell-btn:hover { transform: scale(1.1); }
.bell-btn.has { border-color: color-mix(in srgb, var(--brand-1) 50%, transparent); }
.bell-dot {
  position: absolute; top: -4px; right: -4px;
  min-width: 16px; height: 16px; padding: 0 var(--sp-1);
  border-radius: 999px;
  background: #ef4444; color: #fff;
  font-size: 10px; font-weight: var(--fw-bold);
  display: flex; align-items: center; justify-content: center;
}
.bell-panel {
  position: absolute; top: 42px; right: -60px;
  width: 320px; max-height: 380px; overflow-y: auto;
  background: var(--bg-soft);
  border: 1px solid var(--border);
  border-radius: var(--r-lg);
  box-shadow: var(--shadow-1);
  z-index: 300;
}
/* 官网层头像下拉：轻量账号菜单（跟通知面板同款卡片） */
.site-me-wrap { position: relative; }
.site-me-btn { border: none; background: transparent; padding: 0; cursor: pointer; display: flex; align-items: center; }
.site-me-panel {
  position: absolute; top: 46px; right: 0;
  width: 248px;
  background: var(--bg-soft);
  border: 1px solid var(--border);
  border-radius: var(--r-lg);
  box-shadow: var(--shadow-1);
  z-index: 300;
  padding: 6px;
}
.site-me-head { display: flex; align-items: center; gap: 10px; padding: 10px 10px var(--sp-3); border-bottom: 1px solid var(--border); margin-bottom: var(--sp-1); }
.site-me-avatar {
  width: 40px; height: 40px; border-radius: 50%; flex-shrink: 0;
  display: flex; align-items: center; justify-content: center;
  background: var(--brand-1); color: #fff; font-size: 17px; font-weight: var(--fw-bold);
  object-fit: cover;
}
.site-me-info { min-width: 0; }
.site-me-name { font-size: 14px; font-weight: var(--fw-bold); color: var(--text1); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.site-me-email { font-size: var(--fs-sm); color: var(--text2); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; margin-top: 2px; }
.site-me-item {
  display: block; width: 100%; box-sizing: border-box;
  padding: 10px var(--sp-3); border-radius: 10px;
  font-size: 14px; color: var(--text1); text-decoration: none;
  background: transparent; border: none; cursor: pointer; text-align: left;
}
.site-me-item:hover { background: color-mix(in srgb, var(--brand-1) 8%, transparent); }
.bell-head {
  display: flex; justify-content: space-between; align-items: center;
  padding: var(--sp-3) var(--sp-4);
  border-bottom: 1px solid var(--border);
  position: sticky; top: 0; background: var(--bg-soft);
}
.bell-title { font-size: 14px; font-weight: var(--fw-bold); color: var(--text1); }
.bell-readall {
  border: none; background: none;
  color: var(--brand-1); font-size: var(--fs-sm); cursor: pointer;
}
.bell-all { display: block; width: 100%; border: none; border-top: 1px solid var(--border); background: transparent; color: var(--brand-1); font-weight: var(--fw-bold); font-size: var(--fs-sm); padding: 10px 0; cursor: pointer; }
.bell-empty { padding: 30px 0; text-align: center; color: var(--text2); font-size: var(--fs-md); }
.bell-retry { border: 1px solid var(--border); background: transparent; color: var(--text1); border-radius: 999px; padding: 3px 12px; cursor: pointer; font-family: inherit; }
.bell-item {
  display: flex; align-items: center; gap: 10px;
  padding: 11px var(--sp-4);
  cursor: pointer;
  transition: background .15s;
  border-bottom: 1px solid color-mix(in srgb, var(--border) 60%, transparent);
}
.bell-item:hover { background: color-mix(in srgb, var(--brand-1) 6%, transparent); }
.bell-item.unread { background: color-mix(in srgb, var(--brand-1) 4%, transparent); }
.bell-item.unread::before {
  content: '●'; font-size: 9px; color: var(--brand-1); flex-shrink: 0;
}
.bell-icon { font-size: var(--fs-lg); flex-shrink: 0; display: inline-flex; color: var(--brand-1); }
.bell-icon .app-ic { width: 16px; height: 16px; }
.bell-text {
  flex: 1; font-size: var(--fs-md); color: var(--text1);
  overflow: hidden; white-space: nowrap; text-overflow: ellipsis;
}
.bell-time { font-size: var(--fs-xs); color: var(--text2); flex-shrink: 0; }
/* 单条删除按钮（右侧 ✕，hover 变红） */
.bell-del {
  flex-shrink: 0;
  width: 20px; height: 20px;
  display: flex; align-items: center; justify-content: center;
  border: none; border-radius: 50%;
  background: transparent;
  color: var(--text2);
  font-size: var(--fs-sm);
  cursor: pointer;
  opacity: 0;
  transition: opacity .15s, background .15s, color .15s;
}
.bell-item:hover .bell-del, .bell-item:focus-within .bell-del { opacity: 1; }
.bell-del:hover { background: color-mix(in srgb, var(--danger, #e5484d) 12%, transparent); color: var(--danger, #e5484d); }
.bell-panel-enter-active, .bell-panel-leave-active { transition: opacity .18s ease, transform .18s ease; }
.bell-panel-enter-from, .bell-panel-leave-to { opacity: 0; transform: translateY(-6px); }

.me-link { text-decoration: none; }
.me-avatar {
  width: 30px; height: 30px;
  border-radius: 50%;
  background: linear-gradient(135deg, var(--brand-1), var(--brand-2));
  color: #fff; font-size: var(--fs-md); font-weight: var(--fw-bold);
  display: inline-flex; align-items: center; justify-content: center;
  border: 2px solid var(--bg);
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.18);
  transition: transform .2s;
  overflow: hidden;
}
.me-avatar img { width: 100%; height: 100%; object-fit: cover; }
.me-link:hover .me-avatar { transform: scale(1.08); }

@media (max-width: 900px) {
  .nav-links { display: none; }
  /* 移动端：去掉书房/登录文字按钮（入口已收进汉堡菜单） */
  .nav-right .admin-link { display: none !important; }
  /* 移动端重排：nav-right 占满剩余宽度——主题+通知+消息居中，头像+汉堡靠右贴边 */
  .nav-right { flex: 1; gap: 6px; }
  /* 导航内容占满视口（--layout-max-width 1152px 在手机端不适用，否则两侧 logo/头像被挤出视口） */
  .nav-inner { max-width: 100%; padding: 0 var(--sp-3); }
  .nav-right .bell-wrap { order: 1; margin-left: auto; }
  .nav-right .kb-theme-wrap { order: 2; }
  .nav-right .msg-link { order: 3; }
  .nav-right .me-link { order: 4; margin-left: auto; }
  .nav-right .nav-burger { order: 5; }
  /* 未登录：主题居中，登录在主题右侧、汉堡菜单左侧，汉堡贴最右 */
  .nav-right.logged-out .kb-theme-wrap { order: 0; margin-left: auto; margin-right: auto; }
  .nav-right.logged-out .admin-link { display: inline-flex !important; align-items: center; order: 1; }
  .nav-right.logged-out .nav-burger { order: 2; }
  /* 通知按钮更小 */
  .nav-right .bell-btn { width: 26px; height: 26px; }
  .nav-right .bell-btn .bell-svg { width: 14px; height: 14px; }
  .nav-right .bell-dot { min-width: 13px; height: 13px; font-size: 9px; padding: 0 3px; }
  /* 通知面板移动端：相对视口贴右缘，宽度自适应，不超出屏幕 */
  .nav-right .bell-panel {
    position: fixed;
    top: 56px;
    right: 12px;
    left: auto;
    width: min(320px, calc(100vw - 24px));
  }
  /* 头像与汉堡菜单靠右贴边 */
  .kb-navbar { padding-right: var(--sp-2); }
}
.nav-burger { display: none; background: none; border: none; color: var(--text2); font-size: var(--fs-xl); cursor: pointer; padding: var(--sp-1) var(--sp-2); }
.nav-mobile-menu { position: fixed; top: 56px; right: 12px; z-index: 130; min-width: 170px; background: var(--bg-soft); border: 1px solid var(--border); border-radius: 14px; padding: var(--sp-2); box-shadow: var(--shadow-1); display: flex; flex-direction: column; }
.mm-link { padding: 10px var(--sp-4); border-radius: 10px; color: var(--text2); text-decoration: none; font-size: 14px; }
.mm-link:hover, .mm-link.active { color: var(--brand-1); background: color-mix(in srgb, var(--brand-1) 8%, transparent); }
@media (max-width: 900px) {
  .nav-burger { display: inline-block; }
}.bell-digest { grid-column: 1 / -1; margin: 2px 0 var(--sp-1); padding: 10px var(--sp-3); background: var(--btn-bg); border: 1px solid var(--border); border-radius: 10px; font-size: 12.5px; color: var(--text1); line-height: 1.7; white-space: pre-wrap; }</style>