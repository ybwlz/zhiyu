<!-- 我的菜单：左侧滑出的个人抽屉（头像 + 常用入口，设置在最底部）。
     全局挂载（App.vue），任何页面都能从侧栏知屿旁的汉堡按钮或手机顶栏汉堡打开；
     开抽屉发全局事件 zhiyu:open-profile-drawer（与原来 Profile 内抽屉同一事件）。
     内容取登录用户（auth.user），不再依赖正在看的个人主页数据。 -->
<template>
  <div v-if="drawerOpen && me" class="drawer-mask" @click="closeDrawer"></div>
  <aside v-if="me" class="drawer" :class="{ open: drawerOpen }" :aria-label="$t('我的菜单')"
         @touchstart="onDrawerTouchStart" @touchend="onDrawerTouchEnd">
    <div class="drawer-head">
      <span class="drawer-avatar"><img v-if="me.avatar" :src="me.avatar" alt="" /><span v-else>{{ (me.nickname || me.username || '?').slice(0, 1) }}</span></span>
      <div class="drawer-id">
        <b>{{ me.nickname || me.username }}</b>
        <span>{{ me.bio || $t('这个人很懒，什么也没写') }}</span>
      </div>
      <button ref="drawerCloseRef" class="drawer-close" type="button" :aria-label="$t('关闭菜单')" @click="closeDrawer"><AppIcon name="x" /></button>
    </div>
    <nav class="drawer-nav">
      <button type="button" @click="goDrawer('/zhiyu/edit-profile')"><AppIcon name="pen" /><span>{{ $t('编辑资料') }}</span><i>›</i></button>
      <button type="button" @click="goDrawer('/zhiyu/admin')"><AppIcon name="book" /><span>{{ $t('书房') }}</span><i>›</i></button>
      <button type="button" @click="goDrawer('/zhiyu/drafts')"><AppIcon name="pen" /><span>{{ $t('草稿箱') }}</span><i>›</i></button>
      <button type="button" @click="goDrawer('/zhiyu/recycle-bin')"><AppIcon name="trash" /><span>{{ $t('回收站') }}</span><i>›</i></button>
      <button type="button" @click="goDrawer('/zhiyu/series')"><AppIcon name="book" /><span>{{ $t('合集') }}</span><i>›</i></button>
      <button type="button" @click="goDrawer('/zhiyu/questions')"><AppIcon name="target" /><span>{{ $t('题库') }}</span><i>›</i></button>
      <button type="button" @click="goDrawer('/zhiyu/pet')"><AppIcon name="smile" /><span>{{ $t('宠物') }}</span><i>›</i></button>
      <button type="button" @click="goDrawer('/zhiyu/focus')"><AppIcon name="clock" /><span>{{ $t('专注') }}</span><i>›</i></button>
      <button type="button" @click="goDrawer('/zhiyu/achievements')"><AppIcon name="award" /><span>{{ $t('成就') }}</span><i>›</i></button>
      <button type="button" @click="goDrawer('/zhiyu/tasks')"><AppIcon name="list" /><span>{{ $t('任务中心') }}</span><i>›</i></button>
      <button type="button" @click="goDrawer('/zhiyu/mcp')"><AppIcon name="bot" /><span>{{ $t('外部接入') }}</span><i>›</i></button>
      <button type="button" @click="goDrawer('/zhiyu/user/favorites')"><AppIcon name="star" /><span>{{ $t('收藏') }}</span><i>›</i></button>
      <button type="button" @click="goDrawer('/zhiyu/messages')"><AppIcon name="chat" /><span>{{ $t('消息') }}</span><i>›</i></button>
      <button type="button" @click="goDrawer('/zhiyu/activity')"><AppIcon name="refresh" /><span>{{ $t('动态') }}</span><i>›</i></button>
      <button type="button" @click="goDrawer('/zhiyu/mall')"><AppIcon name="bag" /><span>{{ $t('商城') }}</span><i>›</i></button>
      <button type="button" @click="closeDrawer(); emitCapture()"><AppIcon name="pen" /><span>{{ $t('采集') }}</span><i>›</i></button>
      <button type="button" @click="goDrawer('/zhiyu/user/stats')"><AppIcon name="chart" /><span>{{ $t('学习统计') }}</span><i>›</i></button>
      <button type="button" @click="goDrawer('/zhiyu/docs')"><AppIcon name="book-open" /><span>{{ $t('阅览室') }}</span><i>›</i></button>
      <button type="button" @click="goDrawer('/zhiyu/help-feedback')"><AppIcon name="chat" /><span>{{ $t('帮助与反馈') }}</span><i>›</i></button>
      <button v-if="isAdminUser" type="button" @click="goDrawer('/zhiyu/admin-panel')"><AppIcon name="shield" /><span>{{ $t('管理后台') }}</span><i>›</i></button>
    </nav>
    <div class="drawer-foot">
      <button type="button" @click="goDrawer('/zhiyu/settings')"><AppIcon name="settings" /><span>{{ $t('设置') }}</span><i>›</i></button>
    </div>
  </aside>
</template>

<script setup>
import { ref, computed, watch, onMounted, onUnmounted, nextTick } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '@/stores/auth.js'
import AppIcon from '@/design/AppIcon.vue'

const router = useRouter()
const auth = useAuthStore()
const me = computed(() => auth.user)
const isAdminUser = computed(() => auth.user?.role === 'admin' || auth.user?.role === 'moderator')

// ── 抽屉菜单：点遮罩/左滑/×/Esc 关闭；打开时锁住页面滚动
const drawerOpen = ref(false)
const drawerTouchX = ref(null)
const drawerCloseRef = ref(null)
let drawerPrevFocus = null
const openDrawer = () => {
  drawerPrevFocus = document.activeElement
  drawerOpen.value = true
  try { document.body.style.overflow = 'hidden' } catch (e) { /* 忽略 */ }
  // 键盘打开抽屉：焦点进抽屉（关闭钮），不留在被遮罩盖住的背景里
  nextTick(() => drawerCloseRef.value?.focus({ preventScroll: true }))
}
const closeDrawer = () => {
  const wasOpen = drawerOpen.value
  drawerOpen.value = false
  try { document.body.style.overflow = '' } catch (e) { /* 忽略 */ }
  if (wasOpen && drawerPrevFocus && drawerPrevFocus.isConnected) drawerPrevFocus.focus({ preventScroll: true })
  drawerPrevFocus = null
}
const goDrawer = (to) => { closeDrawer(); if (to) router.push(to) }
const emitCapture = () => { window.dispatchEvent(new CustomEvent('zhiyu:capture')) }
const onDrawerTouchStart = (e) => { drawerTouchX.value = e.touches[0]?.clientX ?? null }
const onDrawerTouchEnd = (e) => {
  if (drawerTouchX.value == null) return
  if (drawerTouchX.value - (e.changedTouches[0]?.clientX ?? drawerTouchX.value) > 60) closeDrawer()
  drawerTouchX.value = null
}
watch(drawerOpen, (open, _old, onCleanup) => {
  if (!open) return
  const onKey = (e) => { if (e.key === 'Escape') closeDrawer() }
  window.addEventListener('keydown', onKey)
  onCleanup(() => window.removeEventListener('keydown', onKey))
})
// 侧栏汉堡（AppShell，知屿 logo 右侧）与手机顶栏汉堡发全局事件开抽屉
const onOpenDrawerEvent = () => { openDrawer() }
onMounted(() => window.addEventListener('zhiyu:open-profile-drawer', onOpenDrawerEvent))
onUnmounted(() => window.removeEventListener('zhiyu:open-profile-drawer', onOpenDrawerEvent))
</script>

<style scoped>
/* ══ 侧边抽屉：左侧滑出，遮罩盖住内容页；设置放最底部 ══ */
.drawer-mask { position: fixed; inset: 0; z-index: 250; background: rgba(0, 0, 0, .38); }
.drawer {
  position: fixed; top: 0; left: 0; bottom: 0; z-index: 260;
  width: min(300px, 84vw);
  background: var(--bg-soft); border-right: 1px solid var(--border);
  box-shadow: 8px 0 32px rgba(0, 0, 0, .18);
  display: flex; flex-direction: column;
  padding: calc(env(safe-area-inset-top, 0px) + 14px) 0 calc(env(safe-area-inset-bottom, 0px) + 14px);
  box-sizing: border-box;
  transform: translateX(-105%); visibility: hidden;
  transition: transform .28s ease, visibility 0s .28s;
}
.drawer.open { transform: none; visibility: visible; transition: transform .28s ease; }
.drawer-head { display: flex; align-items: center; gap: var(--sp-3); padding: 6px 18px 14px; border-bottom: 1px solid var(--border); }
.drawer-avatar {
  width: 48px; height: 48px; border-radius: 50%; flex-shrink: 0;
  background: linear-gradient(135deg, var(--brand-1), var(--brand-2));
  color: #fff; font-size: 19px;
  display: flex; align-items: center; justify-content: center; overflow: hidden;
}
.drawer-avatar img { width: 100%; height: 100%; object-fit: cover; }
.drawer-id { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 3px; }
.drawer-id b { font-size: var(--fs-base); color: var(--text1); overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.drawer-id span { font-size: var(--fs-sm); color: var(--text2); overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.drawer-close { border: none; background: none; color: var(--text2); cursor: pointer; padding: 6px; flex-shrink: 0; }
.drawer-close .app-ic { width: 18px; height: 18px; }
.drawer-close:hover { color: var(--brand-1); }
.drawer-nav { flex: 1; overflow-y: auto; padding: var(--sp-2) 10px; display: flex; flex-direction: column; }
.drawer-nav button, .drawer-foot button {
  display: flex; align-items: center; gap: var(--sp-3); width: 100%;
  padding: 13px 10px; background: none; border: none; border-bottom: 1px solid var(--border);
  cursor: pointer; font-size: 14px; color: var(--text1); text-align: left; font-family: inherit;
}
.drawer-nav button:last-child { border-bottom: none; }
.drawer-nav button .app-ic, .drawer-foot button .app-ic { width: 18px; height: 18px; color: var(--text2); flex-shrink: 0; }
.drawer-nav button span, .drawer-foot button span { flex: 1; min-width: 0; }
.drawer-nav button i, .drawer-foot button i { font-style: normal; color: var(--text2); font-size: var(--fs-lg); flex-shrink: 0; }
.drawer-nav button:hover span, .drawer-foot button:hover span { color: var(--brand-1); }
.drawer-foot { border-top: 1px solid var(--border); padding: var(--sp-2) 10px 0; }
.drawer-foot button { border-bottom: none; }
@media (hover: none) and (pointer: coarse) {
  .drawer-close { min-width: 44px; min-height: 44px; }
  .drawer-nav button, .drawer-foot button { min-height: 48px; }
}
</style>
