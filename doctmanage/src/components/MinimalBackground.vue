<!-- 素底主题背景（墨白/玄黑/商城）：主题底色 + 极淡网格；玄黑另有星层
     （星空档并入玄黑，星星不能跟着丢），颜色全走变量 -->
<template>
  <div class="minimal-backdrop" aria-hidden="true">
    <div class="m-glow m-glow-1"></div>
    <div class="m-glow m-glow-2"></div>
    <div class="m-dots"></div>
    <div class="m-stars"></div>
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
<style scoped>
/* 星层：只在玄黑亮起，替掉规则点阵（点阵在纯黑上像洞洞板）；
   星位写死一组大小不一的径向点，缓慢呼吸不抢正文。 */
.m-stars {
  position: absolute;
  inset: 0;
  opacity: 0;
  background-image:
    radial-gradient(1.5px 1.5px at 12% 18%, rgba(255,255,255,.9), transparent 60%),
    radial-gradient(1px 1px at 28% 64%, rgba(255,255,255,.7), transparent 60%),
    radial-gradient(2px 2px at 44% 30%, rgba(255,244,214,.95), transparent 60%),
    radial-gradient(1px 1px at 58% 82%, rgba(255,255,255,.65), transparent 60%),
    radial-gradient(1.5px 1.5px at 71% 14%, rgba(214,232,255,.9), transparent 60%),
    radial-gradient(1px 1px at 84% 46%, rgba(255,255,255,.75), transparent 60%),
    radial-gradient(2px 2px at 92% 74%, rgba(255,255,255,.85), transparent 60%),
    radial-gradient(1px 1px at 6% 88%, rgba(255,255,255,.6), transparent 60%),
    radial-gradient(1px 1px at 36% 8%, rgba(255,255,255,.7), transparent 60%),
    radial-gradient(1.5px 1.5px at 64% 52%, rgba(255,244,214,.8), transparent 60%),
    radial-gradient(1px 1px at 50% 94%, rgba(255,255,255,.6), transparent 60%),
    radial-gradient(1px 1px at 78% 90%, rgba(214,232,255,.7), transparent 60%),
    radial-gradient(1px 1px at 24px 38px, rgba(255,255,255,.55), transparent 60%),
    radial-gradient(1px 1px at 150px 110px, rgba(255,244,214,.5), transparent 60%),
    radial-gradient(1px 1px at 70px 160px, rgba(214,232,255,.45), transparent 60%);
  background-size: auto, auto, auto, auto, auto, auto, auto, auto, auto, auto, auto, auto,
    280px 280px, 360px 360px, 200px 200px;
  transition: opacity .6s ease;
}
:global(html[data-theme="black"] .m-stars) { opacity: 1; animation: m-twinkle 5s ease-in-out infinite alternate; }
:global(html[data-theme="black"] .m-dots) { display: none; }
@keyframes m-twinkle { from { opacity: .72; } to { opacity: 1; } }
</style>
