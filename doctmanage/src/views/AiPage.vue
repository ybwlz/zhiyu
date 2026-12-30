<!-- AI 助手整页（移动端）：左上角 AI 头像进入。
     复用 AIAssistant 组件，只是切换成整页版式（full-page），
     聊天逻辑、流式输出、工具调用、开场卡片全部沿用，不重复实现。
     P1-16：整页模式在宽屏下默认展开左侧会话历史栏（sessions-default-open），
     窄屏仍为抽屉；会话数据与浮窗共用同一份 localStorage。
     P1-2：本页无自有空状态；响应式布局在 AIAssistant 内（900px 断点），
     这里只给整页容器加基础断点（满高 + 横向不溢出）。 -->
<template>
  <div class="ai-page" :aria-label="$t('AI 助手')">
    <AIAssistant full-page sessions-default-open v-model:open="alwaysOpen" />
  </div>
</template>

<script setup>
import { ref } from 'vue'
import AIAssistant from '@/components/AIAssistant.vue'

// 整页模式下组件内部以 open || fullPage 判定显示，这里保持 true 即可
const alwaysOpen = ref(true)
</script>

<style scoped>
.ai-page { min-height: 100dvh; overflow-x: clip; }

@media (max-width: 900px) {
  /* 窄屏：整页容器贴满视口，聊天面板自身处理抽屉/全屏切换 */
  .ai-page { min-height: 100dvh; }
}
</style>
