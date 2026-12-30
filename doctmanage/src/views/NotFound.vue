<template>
  <div class="nf-page">
    <div class="nf-card">
      <div class="nf-code">4<span class="nf-zero">0</span>4</div>
      <h2 class="nf-title">{{ $t('这片星域还没有笔记') }}</h2>
      <p class="nf-desc">{{ $t('你访问的页面不存在，可能已被移动或删除。') }}</p>
      <div class="nf-actions">
        <button class="nf-btn primary" @click="router.push('/')"><AppIcon name="home" /> {{ $t('返回首页') }}</button>
        <button class="nf-btn" @click="router.push('/zhiyu/notes')"><AppIcon name="compass" /> {{ $t('逛逛笔记广场') }}</button>
        <button class="nf-btn" @click="router.push('/zhiyu/docs')"><AppIcon name="book-open" /> {{ $t('前往阅览室') }}</button>
      </div>
    </div>
  </div>
</template>

<script setup>
import { useRouter } from 'vue-router'
import AppIcon from '@/design/AppIcon.vue'
const router = useRouter()
</script>

<style scoped>
.nf-page {
  min-height: 100vh;
  display: flex; align-items: center; justify-content: center;
  padding: 72px var(--sp-6) 40px;
  box-sizing: border-box;
}
.nf-card {
  text-align: center;
  max-width: 520px;
  padding: 40px 36px;
  border-radius: 24px;
  background: var(--bg-soft);
  border: 1px solid var(--border);
  box-shadow: var(--shadow-1);
}
.nf-code {
  font-size: 64px; font-weight: var(--fw-black); line-height: 1;
  letter-spacing: 4px;
  background: linear-gradient(120deg, var(--brand-1), var(--brand-2));
  -webkit-background-clip: text;
  background-clip: text;
  -webkit-text-fill-color: transparent;
  margin-bottom: 18px;
}
.nf-zero {
  display: inline-block;
  background: linear-gradient(120deg, var(--brand-2), var(--brand-1));
  -webkit-background-clip: text;
  background-clip: text;
  -webkit-text-fill-color: transparent;
  animation: nf-float 2.6s ease-in-out infinite;
}
@keyframes nf-float {
  0%, 100% { transform: translateY(0) rotate(-4deg); }
  50% { transform: translateY(-14px) rotate(4deg); }
}
.nf-title { font-size: 17px; font-weight: var(--fw-bold); color: var(--text1); margin: 0 0 10px; }
.nf-desc { font-size: 13.5px; color: var(--text2); margin: 0 0 22px; }
.nf-actions { display: flex; flex-wrap: wrap; justify-content: center; gap: 10px; }
.nf-btn {
  min-height: 40px; box-sizing: border-box;
  display: inline-flex; align-items: center; gap: 6px;
  padding: 10px 20px; border-radius: 999px; cursor: pointer;
  border: 1px solid var(--border);
  background: var(--btn-bg); color: var(--text2);
  font-size: 13.5px;
  transition: all .2s;
}
.nf-btn .app-ic { width: 15px; height: 15px; }
.nf-btn:hover { color: var(--brand-1); border-color: color-mix(in srgb, var(--brand-1) 45%, transparent); transform: translateY(-2px); }
.nf-btn.primary {
  color: #fff; border-color: transparent;
  background: linear-gradient(120deg, var(--brand-1), var(--brand-2));
}
@media (max-width: 520px) {
  .nf-card { padding: 40px var(--sp-6); }
  .nf-code { font-size: 64px; }
}
</style>