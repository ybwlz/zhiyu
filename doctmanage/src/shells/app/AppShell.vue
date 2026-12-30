<!-- 应用壳：登录后应用（网页端 / 平板 / 宽屏）的唯一导航。
     按方案一（每日简报参考图）：240px 平铺左侧栏，9 项导航，无分组、
     无页脚链接、无版本号——左下角是设置入口（进整页设置）。
     导航 IA 见 docs/ia-nav-unified.md（P1-25 定稿，四端统一：首页/阅览室/笔记广场/
     书房/消息/收藏/我；管理后台、设置、商城、动态收进「我」枢纽）。
     新建笔记不在侧栏：书房页头右上角有唯一的「+ 新建笔记」入口，
     点开即空白编辑器（/zhiyu/edit），文件夹在写完之后再定。
     复习走简报底部的待复习条；修改记录 / 商城 / 设置 / 管理后台收进「我的」。 -->
<template>
  <div class="app-shell" :class="{ 'has-titlebar': isDesktop }">
    <!-- 桌面端标题栏条带（审计 §2.3）：36px 通栏拖拽区，窗口按钮（WindowControls，右上固定 138px）收纳在它上面；
         只在桌面 Tauri 下渲染，网页/平板/手机没有窗口可拖，不占地方。真正的拖拽逻辑在 lib.rs（待补选择器），
         这里先给 CSS 层（-webkit-app-region: drag）与布局（padding-top 36px）占位。 -->
    <div v-if="isDesktop" class="as-titlebar" aria-hidden="true" />
    <aside class="as-side">
      <!-- 品牌行：知屿 logo + 右侧汉堡（开「我的菜单」抽屉，全局可用；2026-11-30 用户要求从我的页头区移到侧栏知屿旁边） -->
      <div class="as-brand-row">
        <button class="as-brand" type="button" @click="go('/zhiyu/learn')" @mouseenter="(e) => showTip(e, $t('回到今日简报'))" @mouseleave="hideTip">
          <span class="as-brand-ic"><AppIcon name="book-open" /></span>
          <span class="as-brand-text">
            <span class="as-logo">{{ $t('知屿') }}</span>
            <span class="as-sub">{{ $t('个人知识库') }}</span>
          </span>
        </button>
        <button class="as-menu-btn" type="button" :aria-label="$t('我的菜单')" :title="$t('我的菜单')" @click="openMyMenu"><AppIcon name="menu" /></button>
      </div>
      <nav class="as-nav" :aria-label="$t('应用导航')">
        <router-link
          v-for="it in items"
          :key="it.to"
          :to="it.to"
          class="as-item"
          :class="{ on: isActive(it) }"
          @mouseenter="(e) => showTip(e, $t(it.label))"
          @mouseleave="hideTip"
        ><span class="as-ic"><AppIcon :name="it.icon" /></span>{{ $t(it.label) }}</router-link>
      </nav>
      <!-- 左下角：设置入口（进整页设置；2026-11-30 用户要求放在左下角） -->
      <div class="as-foot">
        <!-- 通知：桌面侧栏以前只有「消息」，点赞/评论/合集更新这类通知在桌面上
             根本没入口（只有手机顶栏有铃铛）。补在设置上方，未读数挂角标。 -->
        <button v-if="auth.isLogin" type="button" class="as-item as-noti-btn" :aria-label="$t('消息通知')" @click="toggleNoti" @mouseenter="(e) => showTip(e, $t('通知'))" @mouseleave="hideTip">
          <span class="as-ic as-noti-ic"><AppIcon name="bell" /><span v-if="notiUnread > 0" class="as-noti-dot">{{ notiUnread > 99 ? '99+' : notiUnread }}</span></span><span class="as-noti-label">{{ $t('通知') }}</span>
        </button>
        <router-link to="/zhiyu/settings" class="as-item" :class="{ on: route.path.startsWith('/zhiyu/settings') }" @mouseenter="(e) => showTip(e, $t('设置'))" @mouseleave="hideTip"><span class="as-ic"><AppIcon name="settings" /></span>{{ $t('设置') }}</router-link>
      </div>
    </aside>
    <!-- 图标轨悬浮提示：侧栏收成 64px 图标轨时，鼠标移到图标上立刻显示带样式的气泡
         （不用浏览器原生 title：原生白框要等约 1 秒才出、没有样式） -->
    <div class="as-tip" :class="{ show: railTip.show }" :style="{ top: railTip.top + 'px' }" aria-hidden="true">{{ railTip.text }}</div>
    <!-- 通知面板：贴侧栏右侧浮出，点条目去对应页，系统类在面板内展开 -->
    <div v-if="notiOpen" class="as-noti-panel" role="dialog" :aria-label="$t('消息通知')" v-trap.menu="() => notiOpen = false">
      <div class="as-noti-head">
        <span>{{ $t('消息通知') }}</span>
        <button v-if="notiUnread > 0" type="button" class="as-noti-readall" @click="readAllNoti">{{ $t('全部已读') }}</button>
        <button type="button" class="as-noti-close" :aria-label="$t('关闭通知')" @click="notiOpen = false">✕</button>
      </div>
      <div v-if="notiError" class="as-noti-empty">{{ notiError }} <button type="button" class="as-noti-retry" @click="loadNoti">{{ $t('重试') }}</button></div>
      <div v-else-if="!notifications.length" class="as-noti-empty">{{ $t('暂无消息') }}</div>
      <div v-for="n in notifications" :key="n.id" class="as-noti-item" tabindex="0" role="button" :class="{ unread: !n.is_read }" @click="openNoti(n)" @keydown.enter.prevent.self="openNoti(n)" @keydown.space.prevent.self="openNoti(n)">
        <span class="as-noti-icon"><AppIcon :name="notiIcon(n.type)" /></span>
        <span class="as-noti-text">{{ notiText(n) }}</span>
        <span class="as-noti-time">{{ notiTime(n.created_at) }}</span>
        <span v-if="expandedNoti === n.id && notiDetail(n)" class="as-noti-detail">{{ notiDetail(n) }}</span>
        <button type="button" class="as-noti-del" :aria-label="$t('删除这条通知')" @click.stop="delNoti(n)">✕</button>
      </div>
      <button type="button" class="as-noti-all" @click="notiOpen = false; router.push('/zhiyu/notifications')">{{ $t('查看全部 · 分类整理') }}</button>
    </div>
    <main id="main-content" tabindex="-1" class="as-main"><slot /></main>
  </div>
</template>

<script setup>
import { computed, ref, watch, onMounted, onBeforeUnmount } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '@/stores/auth.js'
import { isDesktopApp } from '@/utils/env.js'
import AppIcon from '@/design/AppIcon.vue'
import api from '@/utils/api.js'
import { notiText, notiDetail, notiIcon, notiTime, notiTarget } from '@/utils/notiText.js'
import { t } from '@/i18n/index.js'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const isDesktop = isDesktopApp()

// ── 图标轨悬浮提示 ──
// 只在 768–900px 图标轨模式下显示：侧栏只剩图标、文字藏起来了，鼠标移到哪个图标
// 就立刻在它右侧弹出带样式的气泡（暖纸底 + 铜棕字 + 淡入滑入动画），移开就消失。
// 全宽侧栏文字本来就看得见，不需要提示；≤767px 走手机底栏，也没有图标轨。
const railTip = ref({ show: false, text: '', top: 0 })
const isRail = () => window.matchMedia('(min-width: 768px) and (max-width: 900px)').matches
function showTip(e, text) {
  if (!isRail()) return
  const r = e.currentTarget.getBoundingClientRect()
  railTip.value = { show: true, text, top: r.top + r.height / 2 }
}
function hideTip() { railTip.value.show = false }
window.addEventListener('resize', hideTip)

const openMyMenu = () => { window.dispatchEvent(new CustomEvent('zhiyu:open-profile-drawer')) }

const mePath = computed(() => {
  const key = auth.user?.public_id || auth.user?.id
  return key ? '/zhiyu/user/' + key : '/login'
})

const items = computed(() => [
  { icon: 'home', label: '首页', to: '/zhiyu/learn' },
  { icon: 'book-open', label: '阅览室', to: '/zhiyu/docs' },
  { icon: 'globe', label: '笔记广场', to: '/zhiyu/notes' },
  { icon: 'book', label: '书房', to: '/zhiyu/admin' },
  { icon: 'mail', label: '消息', to: '/zhiyu/messages' },
  { icon: 'star', label: '收藏', to: '/zhiyu/user/favorites' },
  { icon: 'user', label: '我', to: mePath.value },
])

function isActive(it) {
  const p = route.path
  const to = it.to
  if (to === '/zhiyu/docs' || to === '/zhiyu/notes') return p === to || p.startsWith(to + '/')
  if (to === '/zhiyu/user/favorites') return p === to
  if (to === mePath.value) return p === mePath.value
  return p === to
}
const go = (p) => router.push(p)

// ── 通知（桌面侧栏入口，与手机顶栏铃铛同数据同文案）──
const notiOpen = ref(false)
const notifications = ref([])
const notiUnread = ref(0)
const notiError = ref('')
const expandedNoti = ref(null)
async function loadNoti() {
  if (!auth.isLogin) return
  try {
    const res = await api.get('/notifications')
    notifications.value = res.data.list || []
    notiUnread.value = res.data.unread || 0
    notiError.value = ''
  } catch (e) { notiError.value = t('通知没加载出来，点重试看看。') }
}
function toggleNoti() { notiOpen.value = !notiOpen.value; if (notiOpen.value) loadNoti() }
async function readAllNoti() {
  try { await api.post('/notifications/read') } catch (e) { notiError.value = t('全部已读没成功，通知还在，可以重试。'); return }
  notiUnread.value = 0
  notifications.value.forEach(n => (n.is_read = 1))
}
async function delNoti(n) {
  try { await api.delete('/notifications/' + n.id) } catch (e) { notiError.value = t('这条通知没删掉，可以重试。'); return }
  notifications.value = notifications.value.filter(x => x.id !== n.id)
  if (!n.is_read) notiUnread.value = Math.max(0, notiUnread.value - 1)
}
async function openNoti(n) {
  if (!n.is_read) {
    try { await api.post('/notifications/read', { id: n.id }); n.is_read = 1; notiUnread.value = Math.max(0, notiUnread.value - 1) } catch (e) { /* 不挡跳转 */ }
  }
  if (n.type === 'admin_notice' || n.type === 'admin_coins' || n.type === 'redeem' || n.type === 'digest') {
    expandedNoti.value = expandedNoti.value === n.id ? null : n.id
    return
  }
    const target = notiTarget(n)
  if (!target) { notiError.value = t('这条通知对应的内容已经不在了，没法打开了。'); return }
  notiOpen.value = false
  router.push(target)
}
let notiTimer = null
onMounted(() => { loadNoti(); notiTimer = setInterval(loadNoti, 60000) })
onBeforeUnmount(() => clearInterval(notiTimer))
watch(() => auth.isLogin, (v) => { if (v) loadNoti() })
watch(() => route.fullPath, () => { notiOpen.value = false })
</script>

<style scoped>
.app-shell { display: flex; min-height: 100vh; position: relative; z-index: 1; }
/* 桌面端标题栏条带：36px 通栏，固定在顶部；窗口按钮区（右上 138px）留空给 WindowControls */
.as-titlebar {
  position: fixed;
  top: 0; left: 0; right: 0;
  height: 36px;
  padding-right: 138px;
  /* 跟侧栏用同一个底色（--side-bg 只在暖纸主题里定义，其余主题回退到 --bg-soft）：
     之前这里回退写死 #eee4cf，换蓝天/星空/简约主题时顶栏还留在暖纸色，跟页面脱节 */
  background: var(--side-bg, var(--bg-soft));
  border-bottom: 1px solid var(--side-border, var(--border));
  -webkit-app-region: drag;
  z-index: 60;
}
.app-shell.has-titlebar { padding-top: 36px; }
/* 桌面端标题栏条带是 fixed 定位、盖在侧栏上面（z-index 60 > 侧栏 50）：
   侧栏本身也是 fixed top:0，壳的 padding-top 推不动它，品牌行前 8px 会被条带盖住
   （知屿标题顶部被切掉）。侧栏也从 36px 起，品牌完整露出来。 */
.app-shell.has-titlebar .as-side { top: 36px; }
.as-side {
  width: 240px;
  box-sizing: border-box;
  flex-shrink: 0;
  position: fixed;
  left: 0;
  top: 0;
  bottom: 0;
  overflow-y: auto;
  padding: 28px var(--sp-4) 20px;
  border-right: 1px solid var(--side-border, var(--border));
  background: var(--side-bg, var(--bg-soft));
  z-index: 50;
  display: flex;
  flex-direction: column;
}
.as-brand-row { display: flex; align-items: flex-start; gap: 6px; padding: 0 10px 26px; }
.as-brand {
  flex: 1; min-width: 0;
  border: none; background: transparent; cursor: pointer;
  display: flex; align-items: flex-start; gap: var(--sp-3);
  text-align: left; padding: 0;
}
/* 品牌行右侧汉堡：开我的菜单；图标轨模式（768–900px）隐藏，只留 logo 图标 */
.as-menu-btn {
  flex-shrink: 0; width: 40px; height: 40px; margin-top: 1px;
  border-radius: 10px; border: 1px solid var(--border);
  background: transparent; color: var(--text2); cursor: pointer;
  display: inline-flex; align-items: center; justify-content: center;
}
.as-menu-btn:hover { color: var(--brand-1); border-color: color-mix(in srgb, var(--brand-1) 45%, transparent); }
.as-menu-btn .app-ic { width: 18px; height: 18px; }
.as-brand-ic { color: var(--brand-1); display: inline-flex; padding-top: var(--sp-1); }
.as-brand-ic .app-ic { width: 30px; height: 30px; }
.as-brand-text { display: flex; flex-direction: column; gap: 2px; }
.as-logo {
  font-size: 28px; font-weight: var(--fw-xbold); line-height: 1.1; letter-spacing: .04em;
  color: var(--text1);
  font-family: var(--font-display);
}
.as-sub {
  font-size: var(--fs-xs); letter-spacing: .42em; color: var(--text2); white-space: nowrap;
  font-family: var(--font-display);
}
:global(html[lang="en"] .as-sub) { letter-spacing: .08em; }
.as-nav { display: flex; flex-direction: column; flex: 1; }
.as-item {
  display: flex; align-items: center; gap: var(--sp-3);
  padding: 11px 14px; border-radius: var(--r-md);
  color: var(--text2); font-size: var(--fs-base); text-decoration: none;
  line-height: 1.4; margin-bottom: var(--sp-1);
}
.as-item:hover { background: color-mix(in srgb, var(--text2) 8%, transparent); color: var(--text1); }
.as-item.on {
  background: var(--pill-bg, color-mix(in srgb, var(--brand-1) 13%, transparent));
  color: var(--pill-text, var(--brand-1)); font-weight: var(--fw-semi);
}
.as-ic { width: 20px; flex-shrink: 0; display: inline-flex; align-items: center; justify-content: center; color: inherit; }
.as-ic .app-ic { width: 18px; height: 18px; }
.as-foot { border-top: 1px solid var(--side-border, var(--border)); padding-top: 10px; margin-top: var(--sp-2); }
.as-foot .as-item { margin-bottom: 0; }
/* ── 图标轨悬浮提示：暖纸气泡，淡入 + 从左滑入，无延迟（鼠标一到就显示） ── */
.as-tip {
  position: fixed;
  left: 76px;
  z-index: 80;
  transform: translateY(-50%) translateX(-6px);
  padding: 7px var(--sp-3);
  border-radius: 10px;
  background: var(--bg-soft);
  color: var(--text1);
  border: 1px solid var(--border);
  box-shadow: var(--shadow-1);
  font-size: var(--fs-md);
  line-height: 1.4;
  white-space: nowrap;
  opacity: 0;
  pointer-events: none;
  transition: opacity .16s ease, transform .16s ease;
}
.as-tip.show { opacity: 1; transform: translateY(-50%) translateX(0); }
.as-main { flex: 1; min-width: 0; margin-left: 240px; }
.as-noti-btn { width: 100%; border: none; background: transparent; cursor: pointer; font-family: inherit; text-align: left; }
.as-noti-ic { position: relative; }
.as-noti-dot { position: absolute; top: -7px; right: -10px; min-width: 16px; height: 16px; padding: 0 4px; box-sizing: border-box; border-radius: 999px; background: #d9534f; color: #fff; font-size: 10px; line-height: 16px; text-align: center; }
.as-noti-panel { position: fixed; left: 252px; bottom: 20px; width: 360px; max-width: calc(100vw - 276px); max-height: min(560px, calc(100vh - 40px)); overflow-y: auto; z-index: 70; background: var(--bg-soft); border: 1px solid var(--border); border-radius: 14px; box-shadow: var(--shadow-1); padding: 10px; box-sizing: border-box; }
.as-noti-head { display: flex; align-items: center; gap: 8px; padding: 4px 6px 10px; font-weight: var(--fw-bold); color: var(--text1); }
.as-noti-head span { flex: 1; }
.as-noti-readall, .as-noti-retry { border: 1px solid var(--border); background: transparent; color: var(--text1); border-radius: 999px; padding: 3px 12px; cursor: pointer; font-family: inherit; font-size: var(--fs-sm); }
.as-noti-close { border: none; background: transparent; color: var(--text2); cursor: pointer; font-size: 14px; }
.as-noti-empty { padding: 26px 0; text-align: center; color: var(--text2); font-size: var(--fs-md); }
.as-noti-item { display: flex; flex-wrap: wrap; align-items: flex-start; gap: 8px; padding: 10px 8px; border-radius: 10px; cursor: pointer; color: var(--text1); font-size: var(--fs-md); }
.as-noti-item:hover { background: color-mix(in srgb, var(--text2) 8%, transparent); }
.as-noti-item.unread { background: color-mix(in srgb, var(--brand-1) 8%, transparent); }
.as-noti-icon { color: var(--brand-1); display: inline-flex; padding-top: 2px; }
.as-noti-icon .app-ic { width: 16px; height: 16px; }
.as-noti-text { flex: 1; min-width: 0; line-height: 1.5; }
.as-noti-time { color: var(--text2); font-size: var(--fs-xs); white-space: nowrap; padding-top: 3px; }
.as-noti-detail { flex-basis: 100%; color: var(--text2); font-size: var(--fs-sm); line-height: 1.6; white-space: pre-wrap; }
/* ── P1-26 平板断点带：横竖屏都保留侧栏，导航形态不随旋转互换 ── */
/* 平板横屏 901–1100px：侧栏收窄到 200px */
@media (min-width: 901px) and (max-width: 1100px) {
  .as-side { width: 200px; padding: var(--sp-6) var(--sp-3) var(--sp-4); }
  .as-main { margin-left: 200px; }
}
/* 平板竖屏 768–900px：侧栏折叠为 64px 图标轨（只留图标，文字隐藏，hover 显示标题）；
   ≤767px 不挂 AppShell（走手机底栏），所以这里下限 768px，不会误伤手机。 */
@media (min-width: 768px) and (max-width: 900px) {
  .as-side { width: 64px; padding: 20px var(--sp-2) var(--sp-4); }
  .as-brand-row { padding: 0 0 20px; justify-content: center; }
  .as-menu-btn { display: none; }
  .as-brand { padding: 0; justify-content: center; }
  .as-brand-text { display: none; }
  .as-brand-ic .app-ic { width: 26px; height: 26px; }
  .as-item { justify-content: center; padding: 11px 0; font-size: 0; gap: 0; }
  .as-ic .app-ic { width: 20px; height: 20px; }
  .as-main { margin-left: 64px; }
  .as-noti-panel { left: 76px; max-width: calc(100vw - 100px); }
  .as-noti-label { display: none; }
  .as-noti-btn { justify-content: center; }
}
.as-noti-del { border: none; background: transparent; color: var(--text2); cursor: pointer; padding: 2px 6px; }
.as-noti-del:hover { color: #cf3a3a; }
.as-noti-all { display: block; width: 100%; border: none; border-top: 1px solid var(--border); background: transparent; color: var(--brand-1); font-weight: var(--fw-bold); font-size: var(--fs-sm); padding: 10px 0; cursor: pointer; }
</style>
