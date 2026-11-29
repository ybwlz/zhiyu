<!-- AI 助手整页（移动端）：左上角 AI 头像进入。
     复用 AIAssistant 组件，只是切换成整页版式（full-page），
     聊天逻辑、流式输出、工具调用、开场卡片全部沿用，不重复实现。
     P1-16：整页模式在宽屏下默认展开左侧会话历史栏（sessions-default-open），
     窄屏仍为抽屉；会话数据与浮窗共用同一份 localStorage。 -->
<template>
  <AIAssistant full-page sessions-default-open v-model:open="alwaysOpen" />
</template>

<script setup>
import { ref } from 'vue'
import AIAssistant from '@/components/AIAssistant.vue'

// 整页模式下组件内部以 open || fullPage 判定显示，这里保持 true 即可
const alwaysOpen = ref(true)
</script>
