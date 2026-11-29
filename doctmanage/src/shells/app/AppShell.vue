<!-- 应用壳：登录后应用（网页端 / 平板 / 宽屏）的唯一导航。
     按方案一（每日简报参考图）：240px 平铺左侧栏，7 项导航，无分组、
     无页脚链接、无版本号——左下角留空。
     顶部常驻「+ 新建」：书房要求随手可建新笔记，直达空白编辑器（/zhiyu/edit），
     文件夹在写完之后再定。
     复习走简报底部的待复习条；修改记录 / 商城 / 设置 / 管理后台收进「我的」。 -->
<template>
  <div class="app-shell">
    <aside class="as-side">
      <button class="as-brand" type="button" @click="go('/zhiyu/learn')" title="回到今日简报">
        <span class="as-brand-ic"><AppIcon name="book-open" /></span>
        <span class="as-brand-text">
          <span class="as-logo">知屿</span>
          <span class="as-sub">个人知识库</span>
        </span>
      </button>
      <button class="as-new" type="button" @click="go('/zhiyu/edit')">
        <span class="as-new-plus">+</span> 新建笔记
      </button>
      <nav class="as-nav">
        <router-link
          v-for="it in items"
          :key="it.to"
          :to="it.to"
          class="as-item"
          :class="{ on: isActive(it) }"
        ><span class="as-ic"><AppIcon :name="it.icon" /></span>{{ it.label }}</router-link>
      </nav>
      <!-- 左下角刻意留空：版本号、主题切换都不放这里，设置是一整页 -->
      <div class="as-foot" aria-hidden="true" />
    </aside>
    <main class="as-main"><slot /></main>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '@/stores/auth.js'
import AppIcon from '@/design/AppIcon.vue'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

const mePath = computed(() => {
  const key = auth.user?.public_id || auth.user?.id
  return key ? '/zhiyu/user/' + key : '/login'
})

const items = computed(() => [
  { icon: 'book-open', label: '阅览室', to: '/zhiyu/docs' },
  { icon: 'globe', label: '笔记广场', to: '/zhiyu/notes' },
  { icon: 'book', label: '书房', to: '/zhiyu/admin' },
  { icon: 'help', label: '每日一问', to: '/zhiyu/daily' },
  { icon: 'hash', label: '知屿话题', to: '/zhiyu/topics' },
  { icon: 'star', label: '收藏', to: '/zhiyu/user/favorites' },
  { icon: 'user', label: '我的', to: mePath.value },
])

function isActive(it) {
  const p = route.path
  const to = it.to
  if (to === '/zhiyu/docs' || to === '/zhiyu/notes') return p === to || p.startsWith(to + '/')
  if (to === '/zhiyu/user/favorites') return p === to
  if (to === mePath.value) return p.startsWith('/zhiyu/user/') && p !== '/zhiyu/user/favorites' && p !== '/zhiyu/user/stats'
  return p === to
}
const go = (p) => router.push(p)
</script>

<style scoped>
.app-shell { display: flex; min-height: 100vh; position: relative; z-index: 1; }
.as-side {
  width: 240px;
  box-sizing: border-box;
  flex-shrink: 0;
  position: fixed;
  left: 0;
  top: 0;
  bottom: 0;
  overflow-y: auto;
  padding: 28px 16px 20px;
  border-right: 1px solid var(--side-border, var(--border));
  background: var(--side-bg, var(--bg-soft));
  z-index: 50;
  display: flex;
  flex-direction: column;
}
.as-brand {
  border: none; background: transparent; cursor: pointer;
  display: flex; align-items: flex-start; gap: 12px;
  text-align: left; padding: 0 10px 26px;
}
.as-brand-ic { color: var(--brand-1); display: inline-flex; padding-top: 4px; }
.as-brand-ic .app-ic { width: 30px; height: 30px; }
.as-brand-text { display: flex; flex-direction: column; gap: 2px; }
.as-logo {
  font-size: 28px; font-weight: 800; line-height: 1.1; letter-spacing: .04em;
  color: var(--text1);
  font-family: var(--font-display);
}
.as-sub {
  font-size: 11px; letter-spacing: .42em; color: var(--text2);
  font-family: var(--font-display);
}
.as-nav { display: flex; flex-direction: column; flex: 1; }
/* 常驻新建入口：铜色实心，直达空白编辑器（不预选文件夹） */
.as-new {
  display: flex; align-items: center; justify-content: center; gap: 6px;
  width: 100%; padding: 11px 14px; margin-bottom: 12px;
  border: none; border-radius: 12px; cursor: pointer;
  background: var(--brand-1); color: #fff;
  font-size: 14.5px; font-weight: 700;
  transition: filter .15s;
}
.as-new:hover { filter: brightness(1.08); }
.as-new-plus { font-size: 17px; line-height: 1; font-weight: 400; }
.as-item {
  display: flex; align-items: center; gap: 12px;
  padding: 11px 14px; border-radius: 12px;
  color: var(--text2); font-size: 15px; text-decoration: none;
  line-height: 1.4; margin-bottom: 4px;
}
.as-item:hover { background: color-mix(in srgb, var(--text2) 8%, transparent); color: var(--text1); }
.as-item.on {
  background: var(--pill-bg, color-mix(in srgb, var(--brand-1) 13%, transparent));
  color: var(--pill-text, var(--brand-1)); font-weight: 600;
}
.as-ic { width: 20px; flex-shrink: 0; display: inline-flex; align-items: center; justify-content: center; color: inherit; }
.as-ic .app-ic { width: 18px; height: 18px; }
.as-foot { min-height: 8px; }
.as-main { flex: 1; min-width: 0; margin-left: 240px; }
</style>
