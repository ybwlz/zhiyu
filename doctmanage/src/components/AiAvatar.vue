<!-- AI 助手头像：小屿（可爱小岛吉祥物，纯 svg 绘制，不用字印）。
     画在透明底上，宿主容器提供铜棕底（悬浮球 / AI 面板 / 消息列表 / 会话头）。
     配色走暖纸品牌：奶油小岛 + 橄榄绿嫩芽 + 棕墨五官 + 蜜桃腮红。 -->
<template>
  <svg class="ai-mascot" viewBox="0 0 64 64" aria-hidden="true">
    <!-- 嫩芽 -->
    <path d="M32 26 L32 15" stroke="#7a9b5a" stroke-width="2.6" stroke-linecap="round" />
    <path d="M32 17 C27 17 23.5 13.5 23 9 C27.5 9 31 12 32 17 Z" fill="#7a9b5a" />
    <path d="M32 17 C37 17 40.5 13.5 41 9 C36.5 9 33 12 32 17 Z" fill="#6b8f5e" />
    <!-- 小岛 -->
    <path d="M10 46 C14 30 22 25 32 25 C42 25 50 30 54 46 C54 49.5 50 51.5 32 51.5 C14 51.5 10 49.5 10 46 Z" fill="#f7efdc" />
    <!-- 腮红 -->
    <ellipse cx="19.5" cy="43" rx="2.8" ry="1.9" fill="#e8a87c" opacity="0.8" />
    <ellipse cx="44.5" cy="43" rx="2.8" ry="1.9" fill="#e8a87c" opacity="0.8" />
    <!-- 眼睛 -->
    <circle cx="25" cy="39" r="2.7" fill="#4a3423" />
    <circle cx="39" cy="39" r="2.7" fill="#4a3423" />
    <!-- 微笑 -->
    <path d="M28 44.5 Q32 48 36 44.5" stroke="#4a3423" stroke-width="2.2" stroke-linecap="round" fill="none" />
    <!-- 水波 -->
    <path d="M15 57 Q19 54.5 23 57 Q27 54.5 31 57 Q35 54.5 39 57 Q43 54.5 47 57" stroke="#f7efdc" stroke-width="2" stroke-linecap="round" fill="none" opacity="0.6" />
  </svg>
</template>

<style scoped>
.ai-mascot { width: 100%; height: 100%; display: block; }
</style>
