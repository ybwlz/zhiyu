<!-- 素底主题背景（墨白/玄黑/商城）：主题底色 + 极淡网格，颜色全走变量 -->
<template>
  <div class="minimal-backdrop" aria-hidden="true">
    <div class="m-glow m-glow-1"></div>
    <div class="m-glow m-glow-2"></div>
    <div class="m-dots"></div>
  </div>
</template>

<script setup>
</script>

<style scoped>
.minimal-backdrop {
  position: fixed;
  inset: 0;
  z-index: 0;
  overflow: hidden;
  pointer-events: none;
  background: linear-gradient(180deg, var(--bg) 0%, var(--bg-soft) 100%);
}

.m-glow {
  position: absolute;
  border-radius: 50%;
  filter: blur(90px);
}
.m-glow-1 {
  width: 420px;
  height: 420px;
  right: -140px;
  top: -120px;
  background: radial-gradient(circle, color-mix(in srgb, var(--brand-1) 7%, transparent), transparent 70%);
}
.m-glow-2 {
  width: 380px;
  height: 380px;
  left: -120px;
  bottom: -100px;
  background: radial-gradient(circle, color-mix(in srgb, var(--text2) 6%, transparent), transparent 70%);
}

.m-dots {
  position: absolute;
  inset: 0;
  background-image: radial-gradient(circle, color-mix(in srgb, var(--text1) 6%, transparent) 1px, transparent 1px);
  background-size: 26px 26px;
}
</style>