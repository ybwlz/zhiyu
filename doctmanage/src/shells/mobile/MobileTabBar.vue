<!-- 移动端底部栏：简报 | 阅览室 | 广场 | 收藏 | 我的
     · 五个平铺 tab，不放「复习」——复习入口已在简报页的待复习条里
     · 居中的 ＋ 采集按钮已拿掉：采集收进「我的」枢纽页（发 zhiyu:capture 事件）
     仅登录后渲染（未登录是官网态，不显示应用导航）。 -->
<template>
  <nav class="m-tabbar">
    <router-link to="/zhiyu/learn" class="mt-item" :class="{ on: isOn('/zhiyu/learn') }">
      <AppIcon name="doc" />
      <span>简报</span>
    </router-link>

    <router-link to="/zhiyu/docs" class="mt-item" :class="{ on: isOn('/zhiyu/docs') }">
      <AppIcon name="book-open" />
      <span>阅览室</span>
    </router-link>

    <router-link to="/zhiyu/notes" class="mt-item" :class="{ on: isOn('/zhiyu/notes') }">
      <AppIcon name="globe" />
      <span>广场</span>
    </router-link>

    <router-link to="/zhiyu/user/favorites" class="mt-item" :class="{ on: isOn('/zhiyu/user/favorites') }">
      <AppIcon name="star" />
      <span>收藏</span>
    </router-link>

    <router-link :to="myPath" class="mt-item" :class="{ on: isMine }">
      <AppIcon name="user" />
      <span>我的</span>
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

// 「我的」= 自己的主页（沿用已有 /user/:key，不另造个人中心）
const myPath = computed(() => {
  const key = auth.user?.public_id || auth.user?.id
  return key ? '/zhiyu/user/' + key : '/login'
})
const isMine = computed(() => !!auth.user && route.path.startsWith('/zhiyu/user/') && route.path !== '/zhiyu/user/favorites')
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
  height: 54px;
  padding-bottom: env(safe-area-inset-bottom, 0);
  display: flex;
  background: color-mix(in srgb, var(--bg-soft) 92%, transparent);
  backdrop-filter: blur(16px);
  -webkit-backdrop-filter: blur(16px);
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
  font-size: 11px;
  position: relative;
  padding-top: 2px;
}
.mt-item .app-ic { width: 21px; height: 21px; }
.mt-item.on { color: var(--brand-1); font-weight: 600; }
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
</style>
