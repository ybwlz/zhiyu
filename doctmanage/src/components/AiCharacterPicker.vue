<!-- AI 形象选择器：横向一排 4 个形象（小圆球 + 名字），点一下就切换。
     独立组件，不依赖 AIAssistant.vue；主 agent 之后把它放进 AI 面板头里。
     切换时调 setAiCharacter（按用户存 key），并派发 zhiyu-ai-character 事件，
     同页已挂载的 AiAvatar 实例即时换形象；同时 emit change 供父组件接线。 -->
<template>
  <div class="ai-char-picker" role="radiogroup" :aria-label="$t('选择 AI 形象')">
    <button
      v-for="c in CHARACTERS"
      :key="c.id"
      type="button"
      class="ai-char-opt"
      :class="{ on: c.id === selected }"
      :aria-checked="c.id === selected"
      role="radio"
      :title="$t(c.desc)"
      @click="choose(c.id)"
    >
      <span class="ai-char-ball">
        <AiAvatar :character="c.id" mood="idle" />
      </span>
      <span class="ai-char-name">{{ $t(c.name) }}</span>
      <span v-if="c.id === selected" class="ai-char-check" aria-hidden="true">
        <svg viewBox="0 0 12 12"><path d="M2 6.5 L4.8 9 L10 3" fill="none" stroke="#fff" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" /></svg>
      </span>
    </button>
  </div>
</template>

<script setup>
import { onMounted, onUnmounted, ref } from 'vue'
import AiAvatar from './AiAvatar.vue'
import { AI_CHARACTER_EVENT, CHARACTERS, getAiCharacter, setAiCharacter } from '@/utils/aiCharacter.js'

const emit = defineEmits(['change'])

const selected = ref(getAiCharacter())

const choose = (id) => {
  if (selected.value === id) return
  if (!setAiCharacter(id)) return
  selected.value = id
  emit('change', id)
}

// 别处换了形象（比如另一份选择器）时同步选中态
const onCharacterChange = (e) => {
  if (e && e.detail && e.detail.id) selected.value = e.detail.id
}
onMounted(() => window.addEventListener(AI_CHARACTER_EVENT, onCharacterChange))
onUnmounted(() => window.removeEventListener(AI_CHARACTER_EVENT, onCharacterChange))
</script>

<style scoped>
.ai-char-picker {
  display: flex;
  gap: var(--sp-3);
  align-items: flex-start;
}
.ai-char-opt {
  position: relative;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 5px;
  padding: 2px;
  background: none;
  border: none;
  cursor: pointer;
  -webkit-tap-highlight-color: transparent;
}
.ai-char-ball {
  width: 44px;
  height: 44px;
  border-radius: 50%;
  overflow: hidden;
  background: #f7efdc;
  border: 1.5px solid var(--border, rgba(96, 74, 44, 0.16));
  box-sizing: border-box;
  transition: border-color 0.15s, box-shadow 0.15s, transform 0.15s;
}
.ai-char-opt:hover .ai-char-ball { transform: translateY(-1px); }
.ai-char-opt.on .ai-char-ball {
  border: 2px solid var(--brand-1, #9a6a35);
  box-shadow: 0 0 0 2px rgba(154, 106, 53, 0.18);
}
.ai-char-name {
  font-size: var(--fs-sm);
  line-height: 1.2;
  color: var(--text2, rgba(96, 74, 44, 0.78));
}
.ai-char-opt.on .ai-char-name {
  color: var(--brand-1, #9a6a35);
  font-weight: var(--fw-semi);
}
.ai-char-check {
  position: absolute;
  top: -2px;
  right: -2px;
  width: 16px;
  height: 16px;
  border-radius: 50%;
  background: var(--brand-1, #9a6a35);
  display: flex;
  align-items: center;
  justify-content: center;
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.2);
}
.ai-char-check svg { width: 10px; height: 10px; display: block; }
</style>
