<!-- 六只宠物原创矢量形态（与 App 同六只：团团/青青/茸茸/阿玄/小卷/耀）。
     活的动作：呼吸起伏 + 眨眼 + 各自小动作（猫尾巴摇/芽叶晃/茸茸弹/
     墨滴晃/书页角翘/夜灯光晕呼吸），节奏随性格（活泼快、安静慢）；
     sleep 闭眼飘 Z、feed 捧碗、focus 戴专注带。
     prefers-reduced-motion 时全停；自定义宠物回退一株小芽形态。 -->
<template>
  <svg class="pet-figure" :class="['st-' + state, 'tempo-' + tempoVal, 'sp-' + (species || 'custom')]" viewBox="0 0 100 100" role="img" :aria-label="label">
    <g class="pet-breathe">
      <!-- 像素猫 团团：方块拼的猫头 + 摇尾巴 -->
      <g v-if="species === 'pixel_cat'" shape-rendering="crispEdges">
        <g class="pet-tail">
          <rect x="80" y="58" width="8" height="20" fill="#e8a15c"/>
          <rect x="80" y="50" width="8" height="8" fill="#d98a3d"/>
        </g>
        <rect x="22" y="14" width="12" height="14" fill="#e8a15c"/><rect x="66" y="14" width="12" height="14" fill="#e8a15c"/>
        <rect x="26" y="18" width="6" height="6" fill="#f6c9a0"/><rect x="68" y="18" width="6" height="6" fill="#f6c9a0"/>
        <rect x="18" y="26" width="64" height="48" fill="#f0b26b"/>
        <rect x="18" y="62" width="64" height="12" fill="#e8a15c"/>
        <rect x="34" y="26" width="8" height="10" fill="#d98a3d"/><rect x="58" y="26" width="8" height="10" fill="#d98a3d"/>
      </g>
      <!-- 像素苔藓 青青：方块小丘 + 芽叶晃 -->
      <g v-else-if="species === 'pixel_moss'" shape-rendering="crispEdges">
        <g class="pet-sprout">
          <rect x="46" y="12" width="8" height="14" fill="#5d8a4a"/>
          <rect x="34" y="10" width="14" height="8" fill="#7fb069"/><rect x="52" y="6" width="14" height="8" fill="#95c47e"/>
        </g>
        <rect x="30" y="34" width="40" height="12" fill="#7fb069"/>
        <rect x="20" y="46" width="60" height="14" fill="#6a9c57"/>
        <rect x="14" y="60" width="72" height="16" fill="#5d8a4a"/>
        <rect x="26" y="50" width="8" height="8" fill="#95c47e"/><rect x="66" y="64" width="8" height="8" fill="#7fb069"/>
      </g>
      <!-- 卡通苔藓 茸茸：毛茸茸一团，轻轻弹 -->
      <g v-else-if="species === 'cartoon_moss'" class="pet-fluff">
        <path d="M50 18a10 10 0 0 1 12 6 11 11 0 0 1 13 9 11 11 0 0 1 7 13 11 11 0 0 1-4 14 11 11 0 0 1-12 8 11 11 0 0 1-16 4 11 11 0 0 1-16-4 11 11 0 0 1-12-8 11 11 0 0 1-4-14 11 11 0 0 1 7-13 11 11 0 0 1 13-9 10 10 0 0 1 12-6Z" fill="#86b86a"/>
        <path class="pet-sprout" d="M50 24c0-6 3-10 9-12-1 6-4 10-9 12Z" fill="#a8d18d"/>
        <circle cx="34" cy="58" r="5" fill="#f2b8a0" opacity=".8"/><circle cx="66" cy="58" r="5" fill="#f2b8a0" opacity=".8"/>
      </g>
      <!-- 小墨滴 阿玄：墨滴轻轻晃 -->
      <g v-else-if="species === 'ink_drop'" class="pet-wobble">
        <path class="ink-body" d="M50 10c4 14 24 28 24 46a24 22 0 1 1-48 0c0-18 20-32 24-46Z" fill="#2e3440"/>
        <ellipse cx="38" cy="52" rx="6" ry="10" fill="#4c566a" opacity=".7" transform="rotate(-18 38 52)"/>
      </g>
      <!-- 小书页 小卷：卷角的书页，页角翘一翘 -->
      <g v-else-if="species === 'book_page'">
        <path d="M28 14h36l14 14v56a4 4 0 0 1-4 4H28a4 4 0 0 1-4-4V18a4 4 0 0 1 4-4Z" fill="#f7f1de" stroke="#d8c9a3" stroke-width="2"/>
        <path class="pet-corner" d="M64 14v14h14Z" fill="#e8dcc0"/>
        <path d="M34 66h32M34 74h24" stroke="#d8c9a3" stroke-width="3" stroke-linecap="round"/>
      </g>
      <!-- 小夜灯 耀：光晕呼吸 -->
      <g v-else-if="species === 'night_lamp'">
        <circle class="pet-glow" cx="50" cy="44" r="30" fill="#f6c453" opacity=".22"/>
        <path d="M34 22h32l8 30H26Z" fill="#f6c453"/>
        <path d="M26 52h48l-4 8H30Z" fill="#e0a83e"/>
        <rect x="46" y="60" width="8" height="12" fill="#8a6d3b"/>
        <rect x="34" y="72" width="32" height="6" rx="3" fill="#8a6d3b"/>
      </g>
      <!-- 自定义/未知：一株小芽，不冒充六只 -->
      <g v-else>
        <path d="M50 84V52" stroke="#5d8a4a" stroke-width="5" stroke-linecap="round"/>
        <g class="pet-sprout">
          <path d="M50 54C38 54 30 44 30 32c12 0 20 8 20 22Z" fill="#7fb069"/>
          <path d="M50 46c0-12 8-20 20-20 0 12-8 20-20 20Z" fill="#95c47e"/>
        </g>
        <path d="M32 84h36" stroke="#b08968" stroke-width="5" stroke-linecap="round"/>
      </g>
      <!-- 脸：状态差异，眼睛会眨 -->
      <g :stroke="faceColor" stroke-width="3.4" stroke-linecap="round" fill="none">
        <template v-if="state === 'sleep'">
          <path d="M34 50q5 4 10 0M56 50q5 4 10 0"/>
          <circle cx="50" cy="60" r="2.6" fill="none"/>
        </template>
        <template v-else>
          <circle class="pet-eye" cx="39" cy="50" r="2.8" :fill="faceColor" stroke="none"/>
          <circle class="pet-eye" cx="61" cy="50" r="2.8" :fill="faceColor" stroke="none"/>
          <path v-if="state === 'feed'" d="M44 58q6 7 12 0"/>
          <path v-else-if="state === 'focus'" d="M45 60h10"/>
          <path v-else d="M44 58q6 5 12 0"/>
        </template>
      </g>
      <g v-if="state === 'focus'">
        <path d="M24 34q26-12 52 0l-2 9q-24-10-48 0Z" fill="#4a7fb5"/>
        <circle cx="50" cy="31" r="4" fill="#f7f1de"/>
      </g>
    </g>
    <text v-if="state === 'sleep'" class="pet-z" x="74" y="26" font-size="15" font-weight="700" fill="#8aa0b8">Z</text>
    <text v-if="state === 'sleep'" class="pet-z z2" x="84" y="16" font-size="11" font-weight="700" fill="#8aa0b8">z</text>
    <g v-if="state === 'feed'" class="pet-bowl">
      <path d="M32 80h36a18 10 0 0 1-36 0Z" fill="#c96f4a"/>
      <ellipse cx="50" cy="80" rx="18" ry="4" fill="#e08a63"/>
    </g>
  </svg>
</template>

<script setup>
import { computed } from 'vue'
import { petTempo } from '@/utils/webPet.js'
const props = defineProps({
  species: { type: String, default: '' },
  state: { type: String, default: 'idle' }, // idle|sleep|feed|focus
  label: { type: String, default: '宠物' },
  tempo: { type: String, default: '' }, // lively|normal|calm，空=按种类本性
})
const faceColor = computed(() => props.species === 'ink_drop' ? '#eceff4' : '#33402e')
const tempoVal = computed(() => props.tempo || petTempo(props.species, ''))
</script>

<style scoped>
.pet-figure { width: 100%; height: 100%; display: block; --breathe-dur: 3.2s; --blink-dur: 4.6s; --amp: .018; --sway-dur: 3.6s; }
.pet-figure.tempo-lively { --breathe-dur: 1.9s; --blink-dur: 2.9s; --amp: .032; --sway-dur: 2.1s; }
.pet-figure.tempo-calm { --breathe-dur: 4.8s; --blink-dur: 6.8s; --amp: .01; --sway-dur: 5.6s; }
.pet-figure.st-sleep { opacity: .92; --breathe-dur: 5.6s; --amp: .012; }
/* 玄黑下阿玄深墨身沉底：提亮成蓝灰，脸仍浅色可读 */
:global(html[data-theme="black"] .pet-figure .ink-body ) { fill: #5b6b82; }

.pet-breathe { transform-box: fill-box; transform-origin: 50% 92%; animation: pet-breathe var(--breathe-dur) ease-in-out infinite; }
@keyframes pet-breathe {
  0%, 100% { transform: scaleY(1) scaleX(1); }
  50% { transform: scaleY(calc(1 + var(--amp))) scaleX(calc(1 - var(--amp) * .5)); }
}
.pet-eye { transform-box: fill-box; transform-origin: center; animation: pet-blink var(--blink-dur) ease-in-out infinite; }
@keyframes pet-blink {
  0%, 91%, 100% { transform: scaleY(1); }
  94%, 96% { transform: scaleY(.12); }
}
/* 各自小动作 */
.pet-tail { transform-box: fill-box; transform-origin: 20% 100%; animation: pet-tail-wag var(--sway-dur) ease-in-out infinite; }
@keyframes pet-tail-wag { 0%, 100% { transform: rotate(-4deg); } 50% { transform: rotate(9deg); } }
.pet-sprout { transform-box: fill-box; transform-origin: 50% 100%; animation: pet-sway var(--sway-dur) ease-in-out infinite; }
@keyframes pet-sway { 0%, 100% { transform: rotate(-3.5deg); } 50% { transform: rotate(3.5deg); } }
.pet-fluff { transform-box: fill-box; transform-origin: 50% 95%; animation: pet-fluff-bounce var(--breathe-dur) ease-in-out infinite; }
@keyframes pet-fluff-bounce { 0%, 100% { transform: translateY(0); } 50% { transform: translateY(-1.6px); } }
.pet-wobble { transform-box: fill-box; transform-origin: 50% 95%; animation: pet-wobble var(--sway-dur) ease-in-out infinite; }
@keyframes pet-wobble { 0%, 100% { transform: rotate(-1.6deg); } 50% { transform: rotate(1.6deg); } }
.pet-corner { transform-box: fill-box; transform-origin: 0% 0%; animation: pet-corner-flutter var(--sway-dur) ease-in-out infinite; }
@keyframes pet-corner-flutter { 0%, 78%, 100% { transform: rotate(0deg); } 86% { transform: rotate(-7deg); } 93% { transform: rotate(2deg); } }
.pet-glow { transform-box: fill-box; transform-origin: center; animation: pet-glow-pulse var(--breathe-dur) ease-in-out infinite; }
@keyframes pet-glow-pulse { 0%, 100% { opacity: .16; transform: scale(.94); } 50% { opacity: .3; transform: scale(1.05); } }
.pet-z { animation: pet-z-float 2.8s ease-in-out infinite; }
.pet-z.z2 { animation-delay: 1.4s; }
@keyframes pet-z-float { 0%, 100% { transform: translateY(0); opacity: .75; } 50% { transform: translateY(-3px); opacity: 1; } }
.pet-bowl { transform-box: fill-box; transform-origin: 50% 0%; animation: pet-sway 1.6s ease-in-out infinite; }

@media (prefers-reduced-motion: reduce) {
  .pet-figure, .pet-figure * { animation: none !important; }
}
</style>
