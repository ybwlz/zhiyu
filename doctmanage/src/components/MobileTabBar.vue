<!-- 移动端底部栏：发现 | 阅读 | ＋ | 学习 | 我的
     · 不放「复习」——复习入口已在「学习」页的待复习卡片里，避免重复
     · ＋ 是采集动作，居中，不占导航预算
     仅登录后渲染（未登录是官网态，不显示应用导航）。 -->
<template>
  <nav class="m-tabbar">
    <router-link to="/zhiyu/notes" class="mt-item" :class="{ on: isOn('/zhiyu/notes') }">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"
           stroke-linecap="round" stroke-linejoin="round">
        <circle cx="11" cy="11" r="7"/><path d="m20 20-3.6-3.6"/>
      </svg>
      <span>广场</span>
    </router-link>

    <router-link to="/zhiyu/docs" class="mt-item" :class="{ on: isOn('/zhiyu/docs') }">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"
           stroke-linecap="round" stroke-linejoin="round">
        <path d="M12 7c-2-1.6-4.3-2.2-7-2.2v13c2.7 0 5 .6 7 2.2 2-1.6 4.3-2.2 7-2.2v-13c-2.7 0-5 .6-7 2.2Z"/>
        <path d="M12 7v13"/>
      </svg>
      <span>阅览</span>
    </router-link>

    <button class="mt-plus" type="button" aria-label="采集" @click="emit('capture')">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2"
           stroke-linecap="round">
        <path d="M12 5v14M5 12h14"/>
      </svg>
    </button>

    <router-link to="/zhiyu/learn" class="mt-item" :class="{ on: isOn('/zhiyu/learn') }">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"
           stroke-linecap="round" stroke-linejoin="round">
        <path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H19v15H6.5A2.5 2.5 0 0 0 4 20.5Z"/>
        <path d="M4 20.5V5.5"/><path d="M9 8h6"/>
      </svg>
      <span>学习</span>
    </router-link>

    <router-link :to="myPath" class="mt-item" :class="{ on: isMine }">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"
           stroke-linecap="round" stroke-linejoin="round">
        <circle cx="12" cy="8" r="4"/><path d="M4.5 20a7.5 7.5 0 0 1 15 0"/>
      </svg>
      <span>我的</span>
    </router-link>
  </nav>
</template>

<script setup>
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import { useAuthStore } from '@/stores/auth.js'

const emit = defineEmits(['capture'])
const route = useRoute()
const auth = useAuthStore()

const isOn = (base) => route.path === base || route.path.startsWith(base + '/')

// 「我的」= 自己的主页（沿用已有 /user/:key，不另造个人中心）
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
  height: 54px;
  padding-bottom: env(safe-area-inset-bottom, 0);
  display: flex;
  align-items: center;
  justify-content: space-around;
  overflow: hidden;
  z-index: 120;
  background: linear-gradient(
    to top,
    color-mix(in srgb, var(--bg) 72%, transparent) 0%,
    color-mix(in srgb, var(--bg) 32%, transparent) 40px,
    color-mix(in srgb, var(--bg) 8%, transparent) 100%
  );
  backdrop-filter: blur(10px);
}

.mt-item {
  position: relative;
  flex: 1 1 0;
  min-width: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 1px;
  height: 100%;
  font-size: 10px;
  line-height: 1.1;
  color: var(--text2);
  text-decoration: none;
  transition: color .16s ease;
  -webkit-tap-highlight-color: transparent;
}
.mt-item svg { width: 19px; height: 19px; flex-shrink: 0; }
.mt-item span {
  max-width: 100%;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}
.mt-item.on { color: var(--brand-1, #3b82f6); font-weight: 700; }
.mt-item:active { transform: scale(.94); }

/* 中间采集按钮：圆底抬起，视觉上不属于导航格 */
.mt-plus {
  flex: 0 0 46px;
  width: 46px;
  height: 46px;
  border-radius: 50%;
  border: none;
  background: linear-gradient(135deg, var(--brand-1, #3b82f6), var(--brand-2, #6366f1));
  color: #fff;
  display: flex;
  align-items: center;
  justify-content: center;
  box-shadow: 0 6px 18px color-mix(in srgb, var(--brand-1, #3b82f6) 42%, transparent);
  cursor: pointer;
  transition: transform .16s ease;
  -webkit-tap-highlight-color: transparent;
}
.mt-plus svg { width: 21px; height: 21px; }
.mt-plus:active { transform: scale(.9); }

.mt-badge {
  position: absolute;
  top: 3px;
  left: 50%;
  margin-left: 2px;
  min-width: 14px; height: 14px;
  padding: 0 3px;
  border-radius: 7px;
  background: var(--danger, #e5484d);
  color: #fff;
  font-size: 9px;
  line-height: 14px;
  text-align: center;
  font-weight: 700;
}
/* 极窄屏（≤360px）再收一档，保证 5 格不挤出去 */
@media (max-width: 360px) {
  .mt-item { font-size: 9px; }
  .mt-item svg { width: 17px; height: 17px; }
  .mt-plus { flex-basis: 42px; width: 42px; height: 42px; }
}
</style>
