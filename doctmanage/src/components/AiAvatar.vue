<!-- AI 助手头像：小屿（可爱小岛吉祥物，纯 svg 绘制，不用字印）。
     画在透明底上，宿主容器提供铜棕底（悬浮球 / AI 面板 / 消息列表 / 会话头）。
     配色走暖纸品牌：奶油小岛 + 橄榄绿嫩芽 + 棕墨五官 + 蜜桃腮红。
     桌宠动效（批次12-任务10）：眼睛定时眨一下、头顶绿芽轻轻摇；
     sleeping 时眼睛闭上（打瞌睡），Zzz 由悬浮球那边飘。 -->
<template>
  <svg class="ai-mascot" :class="{ sleeping }" viewBox="0 0 64 64" aria-hidden="true">
    <!-- 嫩芽 -->
    <g class="mascot-sprout">
      <path d="M32 26 L32 15" stroke="#7a9b5a" stroke-width="2.6" stroke-linecap="round" />
      <path d="M32 17 C27 17 23.5 13.5 23 9 C27.5 9 31 12 32 17 Z" fill="#7a9b5a" />
      <path d="M32 17 C37 17 40.5 13.5 41 9 C36.5 9 33 12 32 17 Z" fill="#6b8f5e" />
    </g>
    <!-- 小岛 -->
    <path d="M10 46 C14 30 22 25 32 25 C42 25 50 30 54 46 C54 49.5 50 51.5 32 51.5 C14 51.5 10 49.5 10 46 Z" fill="#f7efdc" />
    <!-- 腮红 -->
    <ellipse cx="19.5" cy="43" rx="2.8" ry="1.9" fill="#e8a87c" opacity="0.8" />
    <ellipse cx="44.5" cy="43" rx="2.8" ry="1.9" fill="#e8a87c" opacity="0.8" />
    <!-- 眼睛（睁开） -->
    <g class="mascot-eyes">
      <circle cx="25" cy="39" r="2.7" fill="#4a3423" />
      <circle cx="39" cy="39" r="2.7" fill="#4a3423" />
    </g>
    <!-- 眼睛（闭上：打瞌睡时才显示） -->
    <g class="mascot-eyes-closed">
      <path d="M22 39 Q25 41.8 28 39" stroke="#4a3423" stroke-width="2.2" stroke-linecap="round" fill="none" />
      <path d="M36 39 Q39 41.8 42 39" stroke="#4a3423" stroke-width="2.2" stroke-linecap="round" fill="none" />
    </g>
    <!-- 微笑 -->
    <path d="M28 44.5 Q32 48 36 44.5" stroke="#4a3423" stroke-width="2.2" stroke-linecap="round" fill="none" />
    <!-- 水波 -->
    <path d="M15 57 Q19 54.5 23 57 Q27 54.5 31 57 Q35 54.5 39 57 Q43 54.5 47 57" stroke="#f7efdc" stroke-width="2" stroke-linecap="round" fill="none" opacity="0.6" />
  </svg>
</template>

<script setup>
defineProps({ sleeping: { type: Boolean, default: false } })
</script>

<style scoped>
.ai-mascot { width: 100%; height: 100%; display: block; }

/* 眨眼：平时睁着，每 ~4.4 秒闭合一下（scaleY 压扁眼睛组） */
.mascot-eyes {
  transform-box: fill-box;
  transform-origin: center;
  animation: mascot-blink 4.4s ease-in-out infinite;
}
@keyframes mascot-blink {
  0%, 90%, 100% { transform: scaleY(1); }
  93% { transform: scaleY(0.12); }
  96% { transform: scaleY(1); }
}
/* 绿芽：轻轻左右摇 */
.mascot-sprout {
  transform-box: fill-box;
  transform-origin: 50% 100%;
  animation: mascot-sway 3.4s ease-in-out infinite alternate;
}
@keyframes mascot-sway {
  from { transform: rotate(-7deg); }
  to { transform: rotate(7deg); }
}
/* 打瞌睡：睁眼组藏起来，闭眼弧线显示；绿芽也放慢 */
.mascot-eyes-closed { display: none; }
.ai-mascot.sleeping .mascot-eyes { display: none; }
.ai-mascot.sleeping .mascot-eyes-closed { display: block; }
.ai-mascot.sleeping .mascot-sprout { animation-duration: 6s; }
</style>
