<!-- 应用壳：桌面网页版 /zhiyu/* 的唯一导航。
     左侧栏按内容 / 学习分组，不含「总览」——总览（今日简报）是登录落点，
     点左上角 logo 回去，不占导航位。客户端（Tauri）与移动端不走这里。 -->
<template>
  <div class="app-shell">
    <aside class="as-side">
      <button class="as-brand" type="button" @click="go('/zhiyu/learn')" title="回到今日简报">
        <span class="as-logo">知屿</span>
      </button>
      <nav class="as-nav">
        <div v-for="g in groups" :key="g.label" class="as-group">
          <p class="as-group-label">{{ g.label }}</p>
          <router-link
            v-for="it in g.items"
            :key="it.to"
            :to="it.to"
            class="as-item"
            :class="{ on: isActive(it) }"
          ><span class="as-ic"><AppIcon :name="it.icon" /></span>{{ it.label }}</router-link>
        </div>
      </nav>
      <div class="as-foot">
        <router-link
          v-for="it in footItems"
          :key="it.to"
          :to="it.to"
          class="as-item"
          :class="{ on: isActive(it) }"
        ><span class="as-ic"><AppIcon :name="it.icon" /></span>{{ it.label }}</router-link>
        <router-link
          v-if="isAdmin"
          to="/zhiyu/admin-panel"
          class="as-item"
          :class="{ on: route.path.startsWith('/zhiyu/admin-panel') }"
        ><span class="as-ic"><AppIcon name="settings" /></span>管理后台</router-link>
        <button class="as-write" type="button" @click="go('/zhiyu/edit')"><AppIcon name="pen" />写笔记</button>
      </div>
    </aside>
    <main class="as-main"><slot /></main>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '@/stores/auth.js'
import AppIcon from '@/components/AppIcon.vue'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

const mePath = computed(() => {
  const key = auth.user?.public_id || auth.user?.id
  return key ? '/zhiyu/user/' + key : '/login'
})
const isAdmin = computed(() => auth.user?.role === 'admin' || auth.user?.role === 'moderator')

const groups = [
  {
    label: '内容',
    items: [
      { icon: 'folder', label: '阅览室', to: '/zhiyu/docs' },
      { icon: 'globe', label: '笔记广场', to: '/zhiyu/notes' },
      { icon: 'book', label: '书房', to: '/zhiyu/admin' },
    ],
  },
  {
    label: '学习',
    items: [
      { icon: 'refresh', label: '复习', to: '/zhiyu/review' },
      { icon: 'star', label: '收藏', to: '/zhiyu/user/favorites' },
      { icon: 'help', label: '每日一问', to: '/zhiyu/daily' },
      { icon: 'chat', label: '知屿话题', to: '/zhiyu/topics' },
    ],
  },
]
const footItems = computed(() => [
  { icon: 'clock', label: '修改记录', to: '/zhiyu/activity' },
  { icon: 'bag', label: '商城', to: '/zhiyu/mall' },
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
  width: 232px;
  flex-shrink: 0;
  position: fixed;
  left: 0;
  top: 0;
  bottom: 0;
  overflow-y: auto;
  padding: 20px 14px 16px;
  border-right: 1px solid var(--border);
  background: color-mix(in srgb, var(--bg-soft) 55%, transparent);
  z-index: 50;
  display: flex;
  flex-direction: column;
}
.as-brand {
  border: none; background: transparent; cursor: pointer;
  text-align: left; padding: 2px 10px 16px;
}
.as-logo {
  font-size: 21px; font-weight: 800; letter-spacing: .06em;
  color: var(--text1);
  font-family: var(--font-display, "Noto Serif SC", "Songti SC", "STSong", serif);
}
.as-nav { display: flex; flex-direction: column; gap: 18px; flex: 1; }
.as-group-label {
  margin: 0 0 6px; padding: 0 10px;
  font-size: 11.5px; color: var(--text2); letter-spacing: .08em;
}
.as-item {
  position: relative;
  display: flex; align-items: center; gap: 10px;
  padding: 9px 12px; border-radius: 9px;
  color: var(--text2); font-size: 14px; text-decoration: none;
  line-height: 1.4; margin-bottom: 2px;
}
.as-item:hover { background: color-mix(in srgb, var(--text2) 9%, transparent); color: var(--text1); }
.as-item.on {
  background: color-mix(in srgb, var(--brand-1) 13%, transparent);
  color: var(--brand-1); font-weight: 600;
}
.as-item.on::before {
  content: '';
  position: absolute; left: -14px; top: 8px; bottom: 8px; width: 3px;
  border-radius: 0 3px 3px 0; background: var(--brand-1);
}
.as-ic { width: 20px; flex-shrink: 0; display: inline-flex; align-items: center; justify-content: center; color: inherit; }
.as-ic .app-ic { width: 17px; height: 17px; }
.as-foot {
  margin-top: 16px; padding-top: 12px;
  border-top: 1px solid var(--border);
  display: flex; flex-direction: column;
}
.as-write {
  margin-top: 10px; width: 100%; padding: 10px; border: none; border-radius: 10px;
  color: #fff; font-weight: 700; font-size: 13px; cursor: pointer;
  background: linear-gradient(120deg, var(--brand-1), var(--brand-2));
  display: flex; align-items: center; justify-content: center; gap: 7px;
}
.as-write .app-ic { width: 15px; height: 15px; }
.as-main { flex: 1; min-width: 0; margin-left: 232px; }
</style>
