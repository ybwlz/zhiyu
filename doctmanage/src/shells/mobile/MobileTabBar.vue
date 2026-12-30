<!-- 移动端底部栏：首页 | 阅览室 | 广场 | 消息 | 我
     · 五个平铺 tab，不放「复习」——复习入口已在首页的待复习条里
     · 收藏不在底栏：收进「我的」枢纽页；消息（原私信）占原来收藏的位置
     · 居中的 ＋ 采集按钮已拿掉：采集收进「我的」枢纽页（发 zhiyu:capture 事件）
     应用层渲染，游客也有（主 tab 不挂顶栏，游客没底栏就被困；点需登录的 tab 走守卫唤登录）。 -->
<template>
  <nav class="m-tabbar" :aria-label="$t('底部导航')">
    <router-link to="/zhiyu/learn" class="mt-item" :class="{ on: isOn('/zhiyu/learn') }">
      <AppIcon name="doc" />
      <span>{{ $t('首页') }}</span>
    </router-link>

    <router-link to="/zhiyu/docs" class="mt-item" :class="{ on: isOn('/zhiyu/docs') }">
      <AppIcon name="book-open" />
      <span>{{ $t('阅览室') }}</span>
    </router-link>

    <router-link to="/zhiyu/notes" class="mt-item" :class="{ on: isOn('/zhiyu/notes') }">
      <AppIcon name="globe" />
      <span>{{ $t('广场') }}</span>
    </router-link>

    <router-link to="/zhiyu/messages" class="mt-item" :class="{ on: isOn('/zhiyu/messages') }">
      <AppIcon name="chat" />
      <span>{{ $t('消息') }}</span>
    </router-link>

    <router-link :to="myPath" class="mt-item" :class="{ on: isMine }">
      <AppIcon name="user" />
      <span>{{ $t('我') }}</span>
    </router-link>
  </nav>
</template>

<script setup>
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import { useAuthStore } from '@/stores/auth.js'
import AppIcon from '@/design/AppIcon.vue'

const route = useRoute()
const auth = useAuthStore()

const isOn = (base) => route.path === base || route.path.startsWith(base + '/')

// 「我」= 自己的主页（沿用已有 /user/:key，不另造个人中心）
const myPath = computed(() => {
  const key = auth.user?.public_id || auth.user?.id
  return key ? '/zhiyu/user/' + key : '/login'
})
const isMine = computed(() => !!auth.user && route.path.startsWith('/zhiyu/user/'))
</script>

<style scoped>
.m-tabbar {
  position: fixed;
  left: 0;
  right: 0;
  bottom: 0;
  width: 100%;
  max-width: 100vw;
  box-sizing: border-box;
  /* 安全区：总高 54px + 手势条，内容区仍是 54px（border-box，padding-bottom 是手势条留白） */
  height: calc(54px + var(--sab));
  padding-bottom: var(--sab);
  display: flex;
  background: var(--bg-soft);
  border-top: 1px solid var(--border);
  z-index: 200;
}
.mt-item {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 2px;
  color: var(--text2);
  text-decoration: none;
  font-size: var(--fs-xs);
  position: relative;
  padding-top: 2px;
}
.mt-item .app-ic { width: 21px; height: 21px; }
.mt-item.on { color: var(--brand-1); font-weight: var(--fw-semi); }
.mt-item.on::before {
  content: '';
  position: absolute;
  top: 0;
  left: 50%;
  transform: translateX(-50%);
  width: 22px;
  height: 3px;
  border-radius: 0 0 3px 3px;
  background: var(--brand-1);
}


/* ── 商城导航样式：真换形态（只动手机底栏，桌面侧栏不受影响）── */
/* 浮岛：底栏浮成一座小岛，选中项胶囊带名字 */
:global(html[data-nav-style="floating_island"] .m-tabbar ) {
  left: 14px; right: 14px; bottom: calc(10px + var(--sab)); width: auto;
  height: 56px; padding-bottom: 0; border: 1px solid var(--border); border-radius: 999px;
  box-shadow: 0 12px 32px rgba(0,0,0,.22); padding-left: 8px; padding-right: 8px;
}
:global(html[data-nav-style="floating_island"] .mt-item.on ) { background: color-mix(in srgb, var(--brand-1) 14%, transparent); border-radius: 999px; margin: 6px 2px; }
:global(html[data-nav-style="floating_island"] .mt-item.on::before ) { display: none; }
/* 墨滴相连：选中墨滴胶囊 + 一条墨线把五个入口连起来 */
:global(html[data-nav-style="ink_link"] .m-tabbar ) { border-top: none; }
:global(html[data-nav-style="ink_link"] .m-tabbar::before ) {
  content: ''; position: absolute; left: 10%; right: 10%; top: 16px; height: 4px;
  border-radius: 99px; background: color-mix(in srgb, var(--brand-1) 30%, transparent);
}
:global(html[data-nav-style="ink_link"] .mt-item .app-ic ) { position: relative; }
:global(html[data-nav-style="ink_link"] .mt-item.on::before ) {
  top: 5px; width: 40px; height: 26px; border-radius: 999px; z-index: 0;
}
:global(html[data-nav-style="ink_link"] .mt-item.on .app-ic ) { color: #fff; }
:global(html[data-nav-style="ink_link"] .mt-item.on span ) { position: relative; }
/* 伸缩标签：选中项伸展开露出名字，其余只留图标 */
:global(html[data-nav-style="stretch_label"] .mt-item ) { flex: 0.7; transition: flex .25s ease; }
:global(html[data-nav-style="stretch_label"] .mt-item span ) { display: none; }
:global(html[data-nav-style="stretch_label"] .mt-item.on ) { flex: 1.6; background: color-mix(in srgb, var(--brand-1) 14%, transparent); border-radius: 999px; margin: 7px 4px; flex-direction: row; gap: 6px; }
:global(html[data-nav-style="stretch_label"] .mt-item.on span ) { display: inline; }
:global(html[data-nav-style="stretch_label"] .mt-item.on::before ) { display: none; }
/* 聚光追踪：深墨底栏，一束光追着选中项 */
:global(html[data-nav-style="spotlight"] .m-tabbar ) { background: #17181a; border-top-color: #17181a; }
:global(html[data-nav-style="spotlight"] .mt-item ) { color: rgba(255,255,255,.55); }
:global(html[data-nav-style="spotlight"] .mt-item.on ) { color: #ffd678; }
:global(html[data-nav-style="spotlight"] .mt-item.on::before ) {
  top: 0; width: 0; height: 0; background: transparent; border-radius: 0;
  border-left: 22px solid transparent; border-right: 22px solid transparent;
  border-top: 40px solid rgba(255,214,120,.28);
}
</style>
