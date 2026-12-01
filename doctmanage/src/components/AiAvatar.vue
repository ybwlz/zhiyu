<!-- AI 助手头像：4 个手绘虚拟形象（同一套 SVG 语言、同一 viewBox 64x64，
     都能装进圆球里）+ 一套动作（由 mood prop 驱动）。
     画在透明底上，宿主容器提供铜棕底（悬浮球 / AI 面板 / 消息列表 / 会话头）。
     配色走暖纸品牌：奶油 #f7efdc + 橄榄绿 #7a9b5a + 棕墨 #4a3423 + 蜜桃腮红 #e8a87c，
     点缀铜棕 #9a6a35 / 暖黄 #f2c94c / 印章红 #c96f4a；不用 emoji、不用渐变。
     形象：island 小屿（奶油小岛 + 绿芽）、boat 小舟（小木船 + 波纹 + 小旗）、
     lighthouse 小灯塔（礁石 + 暖黄光束）、book 小书（翻开的书 + 绿芽书签）。
     动作 mood：idle 浮动+眨眼+摇摆 / thinking 微倾+头顶三小点 /
     happy 蹦一下+大笑+星星 / sleep 闭眼+Z 往上飘 /
     wave 轻摆+旗子/绿芽挥动 / celebrate 跳一下+星星闪烁。
     兼容旧用法：sleeping prop 仍有效（等价于 mood="sleep"）；character 不传时读存取里的选择。 -->
<template>
  <svg class="ai-mascot" :class="['mood-' + effectiveMood, { sleeping: effectiveMood === 'sleep' }]" viewBox="0 0 64 64" aria-hidden="true">
    <g class="mascot-bob">
      <!-- ═══ 小屿 island（现有形象，原样保留） ═══ -->
      <g v-if="activeCharacter === 'island'">
        <g class="mascot-sway">
          <path d="M32 26 L32 15" stroke="#7a9b5a" stroke-width="2.6" stroke-linecap="round" />
          <path d="M32 17 C27 17 23.5 13.5 23 9 C27.5 9 31 12 32 17 Z" fill="#7a9b5a" />
          <path d="M32 17 C37 17 40.5 13.5 41 9 C36.5 9 33 12 32 17 Z" fill="#6b8f5e" />
        </g>
        <path d="M10 46 C14 30 22 25 32 25 C42 25 50 30 54 46 C54 49.5 50 51.5 32 51.5 C14 51.5 10 49.5 10 46 Z" fill="#f7efdc" />
        <ellipse cx="19.5" cy="43" rx="2.8" ry="1.9" fill="#e8a87c" opacity="0.8" />
        <ellipse cx="44.5" cy="43" rx="2.8" ry="1.9" fill="#e8a87c" opacity="0.8" />
        <g class="mascot-eyes">
          <circle cx="25" cy="39" r="2.7" fill="#4a3423" />
          <circle cx="39" cy="39" r="2.7" fill="#4a3423" />
        </g>
        <g class="mascot-eyes-closed">
          <path d="M22 39 Q25 41.8 28 39" stroke="#4a3423" stroke-width="2.2" stroke-linecap="round" fill="none" />
          <path d="M36 39 Q39 41.8 42 39" stroke="#4a3423" stroke-width="2.2" stroke-linecap="round" fill="none" />
        </g>
        <path class="mascot-smile" d="M28 44.5 Q32 48 36 44.5" stroke="#4a3423" stroke-width="2.2" stroke-linecap="round" fill="none" />
        <path class="mascot-smile-big" d="M27 44 Q32 51 37 44 Q32 47.5 27 44 Z" fill="#4a3423" />
        <path d="M15 57 Q19 54.5 23 57 Q27 54.5 31 57 Q35 54.5 39 57 Q43 54.5 47 57" stroke="#f7efdc" stroke-width="2" stroke-linecap="round" fill="none" opacity="0.6" />
      </g>

      <!-- ═══ 小舟 boat ═══ -->
      <g v-if="activeCharacter === 'boat'">
        <!-- 桅杆 + 帆 -->
        <path d="M32 38 L32 16" stroke="#7c4f27" stroke-width="2.4" stroke-linecap="round" />
        <path d="M33.5 18 L33.5 35 L45 35 Z" fill="#f7efdc" stroke="#d8c9a8" stroke-width="1" stroke-linejoin="round" />
        <!-- 小旗（摇摆件，从桅杆处挥动） -->
        <g class="mascot-sway mascot-sway-flag">
          <path d="M32 14 L41 16.5 L32 19.5 Z" fill="#c96f4a" />
        </g>
        <!-- 船身 -->
        <path d="M13 38 L51 38 L45 47 Q32 50 19 47 Z" fill="#a9743f" />
        <path d="M13 38 L51 38" stroke="#7c4f27" stroke-width="2" stroke-linecap="round" />
        <path d="M16.5 42.5 L47.5 42.5" stroke="#8a5a2e" stroke-width="1.3" stroke-linecap="round" opacity="0.55" />
        <ellipse cx="20" cy="44.5" rx="2.4" ry="1.6" fill="#e8a87c" opacity="0.8" />
        <ellipse cx="44" cy="44.5" rx="2.4" ry="1.6" fill="#e8a87c" opacity="0.8" />
        <g class="mascot-eyes">
          <circle cx="26" cy="42.5" r="2.3" fill="#4a3423" />
          <circle cx="38" cy="42.5" r="2.3" fill="#4a3423" />
        </g>
        <g class="mascot-eyes-closed">
          <path d="M23.5 42.5 Q26 45 28.5 42.5" stroke="#4a3423" stroke-width="2" stroke-linecap="round" fill="none" />
          <path d="M35.5 42.5 Q38 45 40.5 42.5" stroke="#4a3423" stroke-width="2" stroke-linecap="round" fill="none" />
        </g>
        <path class="mascot-smile" d="M29.5 45.8 Q32 48 34.5 45.8" stroke="#4a3423" stroke-width="2" stroke-linecap="round" fill="none" />
        <path class="mascot-smile-big" d="M28.5 45.5 Q32 50 35.5 45.5 Q32 48 28.5 45.5 Z" fill="#4a3423" />
        <!-- 两道波纹 -->
        <path d="M12 55.5 Q16 53 20 55.5 Q24 53 28 55.5 Q32 53 36 55.5 Q40 53 44 55.5 Q48 53 52 55.5" stroke="#f7efdc" stroke-width="2" stroke-linecap="round" fill="none" opacity="0.55" />
        <path d="M18 60 Q22 58 26 60 Q30 58 34 60 Q38 58 42 60" stroke="#f7efdc" stroke-width="1.8" stroke-linecap="round" fill="none" opacity="0.4" />
      </g>

      <!-- ═══ 小灯塔 lighthouse ═══ -->
      <g v-if="activeCharacter === 'lighthouse'">
        <!-- 光束（摇摆件，从灯室处轻轻扫动） -->
        <g class="mascot-sway">
          <path d="M28 15 L9 10 L9 20 Z" fill="#f2c94c" opacity="0.3" />
          <path d="M36 15 L55 10 L55 20 Z" fill="#f2c94c" opacity="0.3" />
        </g>
        <!-- 礁石 -->
        <path d="M12 52 C16 45 22 45 26 50 C30 45 34 45 38 50 C42 45 48 45 52 52 L52 54 L12 54 Z" fill="#cbb694" />
        <!-- 塔身 -->
        <path d="M27 50 L29 22 L35 22 L37 50 Z" fill="#f7efdc" />
        <path d="M28.4 30 L35.6 30 L35.3 33.5 L28.7 33.5 Z" fill="#9a6a35" />
        <path d="M27.8 44 L36.2 44 L35.9 47.5 L28.1 47.5 Z" fill="#9a6a35" />
        <!-- 灯室 + 穹顶 -->
        <path d="M28 13 Q32 8 36 13 Z" fill="#9a6a35" />
        <rect x="28.5" y="13" width="7" height="8" fill="#f2c94c" stroke="#9a6a35" stroke-width="1.4" />
        <path d="M27 21.5 L37 21.5" stroke="#9a6a35" stroke-width="1.6" stroke-linecap="round" />
        <ellipse cx="26.5" cy="39" rx="2" ry="1.4" fill="#e8a87c" opacity="0.8" />
        <ellipse cx="37.5" cy="39" rx="2" ry="1.4" fill="#e8a87c" opacity="0.8" />
        <g class="mascot-eyes">
          <circle cx="29.5" cy="37" r="2.1" fill="#4a3423" />
          <circle cx="34.5" cy="37" r="2.1" fill="#4a3423" />
        </g>
        <g class="mascot-eyes-closed">
          <path d="M27.5 37 Q29.5 39.3 31.5 37" stroke="#4a3423" stroke-width="1.9" stroke-linecap="round" fill="none" />
          <path d="M32.5 37 Q34.5 39.3 36.5 37" stroke="#4a3423" stroke-width="1.9" stroke-linecap="round" fill="none" />
        </g>
        <path class="mascot-smile" d="M30 40.5 Q32 42.5 34 40.5" stroke="#4a3423" stroke-width="1.9" stroke-linecap="round" fill="none" />
        <path class="mascot-smile-big" d="M29 40 Q32 45.5 35 40 Q32 43 29 40 Z" fill="#4a3423" />
        <!-- 塔基水波 -->
        <path d="M14 58.5 Q18 56 22 58.5 Q26 56 30 58.5 Q34 56 38 58.5 Q42 56 46 58.5" stroke="#f7efdc" stroke-width="1.8" stroke-linecap="round" fill="none" opacity="0.55" />
      </g>

      <!-- ═══ 小书 book ═══ -->
      <g v-if="activeCharacter === 'book'">
        <!-- 书签 + 绿芽（摇摆件，从书页顶部垂下轻摆） -->
        <g class="mascot-sway mascot-sway-top">
          <path d="M47 29 C45.5 29 44.5 27.5 44.5 25.5 C46.5 25.5 47 27 47 29 Z" fill="#7a9b5a" />
          <path d="M47 29 C48.5 29 49.5 27.5 49.5 25.5 C47.5 25.5 47 27 47 29 Z" fill="#6b8f5e" />
          <path d="M45 32 L49 32 L49 43 L47 40.5 L45 43 Z" fill="#7a9b5a" />
        </g>
        <!-- 书皮 -->
        <path d="M10 40 C18 34 26 34 32 38 C38 34 46 34 54 40 L54 52 C46 46 38 46 32 50 C26 46 18 46 10 52 Z" fill="#9a6a35" />
        <!-- 书页 -->
        <path d="M12 41 C19 36 26 36.5 31 39.5 L31 50 C26 47 19 46.5 12 50 Z" fill="#fbf6e8" />
        <path d="M52 41 C45 36 38 36.5 33 39.5 L33 50 C38 47 45 46.5 52 50 Z" fill="#fbf6e8" />
        <path d="M32 38.5 L32 50.5" stroke="#d8c9a8" stroke-width="1.2" stroke-linecap="round" />
        <!-- 页内短横线 -->
        <path d="M14.5 45 L22 44" stroke="#4a3423" stroke-width="1.3" stroke-linecap="round" opacity="0.3" />
        <path d="M42 44 L49.5 45" stroke="#4a3423" stroke-width="1.3" stroke-linecap="round" opacity="0.3" />
        <ellipse cx="21" cy="45.5" rx="2.2" ry="1.5" fill="#e8a87c" opacity="0.8" />
        <ellipse cx="43" cy="45.5" rx="2.2" ry="1.5" fill="#e8a87c" opacity="0.8" />
        <g class="mascot-eyes">
          <circle cx="26" cy="42.5" r="2.3" fill="#4a3423" />
          <circle cx="38" cy="42.5" r="2.3" fill="#4a3423" />
        </g>
        <g class="mascot-eyes-closed">
          <path d="M23.5 42.5 Q26 45 28.5 42.5" stroke="#4a3423" stroke-width="2" stroke-linecap="round" fill="none" />
          <path d="M35.5 42.5 Q38 45 40.5 42.5" stroke="#4a3423" stroke-width="2" stroke-linecap="round" fill="none" />
        </g>
        <path class="mascot-smile" d="M29 46 Q32 48.5 35 46" stroke="#4a3423" stroke-width="2" stroke-linecap="round" fill="none" />
        <path class="mascot-smile-big" d="M28.5 45.5 Q32 51 35.5 45.5 Q32 48.5 28.5 45.5 Z" fill="#4a3423" />
      </g>

      <!-- 思考：头顶三小点（仅 thinking 显示） -->
      <g class="mascot-think" fill="#4a3423">
        <circle class="think-dot dot-1" cx="47" cy="13" r="1.9" />
        <circle class="think-dot dot-2" cx="53" cy="9.5" r="1.9" />
        <circle class="think-dot dot-3" cx="59" cy="13" r="1.9" />
      </g>
      <!-- 打瞌睡：一个 Z 慢慢往上飘（仅 sleep 显示，SVG 手绘 Z 形，不用文字） -->
      <g class="mascot-zzz">
        <path d="M46 20 L54 20 L46 27 L54 27" stroke="#4a3423" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" fill="none" />
      </g>
      <!-- 星星：happy 闪 1 颗，celebrate 闪 3 颗 -->
      <g class="mascot-sparkles" fill="#d9a441">
        <path class="mascot-sparkle sparkle-1" d="M53 5.5 L54.3 9.7 L58.5 11 L54.3 12.3 L53 16.5 L51.7 12.3 L47.5 11 L51.7 9.7 Z" />
        <path class="mascot-sparkle sparkle-2" d="M11 10 L12 13.2 L15.2 14.2 L12 15.2 L11 18.4 L10 15.2 L6.8 14.2 L10 13.2 Z" />
        <path class="mascot-sparkle sparkle-3" d="M56 28 L56.9 30.8 L59.7 31.7 L56.9 32.6 L56 35.4 L55.1 32.6 L52.3 31.7 L55.1 30.8 Z" />
      </g>
    </g>
  </svg>
</template>

<script setup>
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { AI_CHARACTER_EVENT, getAiCharacter } from '@/utils/aiCharacter.js'
import { useAuthStore } from '@/stores/auth.js'

const props = defineProps({
  // 形象 id：不传则读存取里的选择（按用户区分）；传了则以 prop 为准
  character: { type: String, default: '' },
  // 动作：idle / thinking / happy / sleep / wave / celebrate，默认 idle
  // （validator 里直接写字面量：defineProps 会被提升，不能引用本地声明的 MOODS 变量）
  mood: { type: String, default: 'idle', validator: (v) => ['idle', 'thinking', 'happy', 'sleep', 'wave', 'celebrate'].includes(v) },
  // 兼容旧用法：sleeping=true 等价于 mood="sleep"（悬浮球打瞌睡传这个）
  sleeping: { type: Boolean, default: false },
})

const auth = useAuthStore()
// 没显式传 character 时，用存取里的选择（按用户）；选形象后即时刷新
const storedCharacter = ref(getAiCharacter())
const onCharacterChange = (e) => {
  if (e && e.detail && e.detail.id) storedCharacter.value = e.detail.id
}
onMounted(() => window.addEventListener(AI_CHARACTER_EVENT, onCharacterChange))
onUnmounted(() => window.removeEventListener(AI_CHARACTER_EVENT, onCharacterChange))
// 换号/退出后重读该用户的选择，不把上一个用户的形象带过来
watch(
  () => (auth.user && (auth.user.id ?? auth.user.public_id)) || null,
  () => { storedCharacter.value = getAiCharacter() },
)

const activeCharacter = computed(() => props.character || storedCharacter.value || 'island')
const effectiveMood = computed(() => (props.sleeping ? 'sleep' : props.mood))
</script>

<style scoped>
.ai-mascot { width: 100%; height: 100%; display: block; }

/* ── 身体：各 mood 的整体动作（绕底部中心转，SVG transform-origin 用 fill-box） ── */
.mascot-bob { transform-box: fill-box; transform-origin: 50% 100%; }
.mood-idle .mascot-bob { animation: mascot-float 3.6s ease-in-out infinite alternate; }
.mood-thinking .mascot-bob { animation: mascot-tilt 2.8s ease-in-out infinite alternate; }
.mood-happy .mascot-bob { animation: mascot-hop 0.6s ease-in-out infinite; }
.mood-sleep .mascot-bob { animation: mascot-float 6s ease-in-out infinite alternate; }
.mood-wave .mascot-bob { animation: mascot-rock 0.5s ease-in-out infinite alternate; }
.mood-celebrate .mascot-bob { animation: mascot-jump 0.55s ease-in-out infinite; }
@keyframes mascot-float {
  from { transform: translateY(-1.2px); }
  to { transform: translateY(1.2px); }
}
@keyframes mascot-tilt {
  from { transform: rotate(-3deg) translateY(-0.5px); }
  to { transform: rotate(2.5deg) translateY(-1.5px); }
}
@keyframes mascot-hop {
  0%, 100% { transform: translateY(0); }
  50% { transform: translateY(-4.5px); }
}
@keyframes mascot-jump {
  0%, 100% { transform: translateY(0); }
  50% { transform: translateY(-6px); }
}
@keyframes mascot-rock {
  from { transform: rotate(-4deg); }
  to { transform: rotate(4deg); }
}

/* ── 眨眼：平时睁着，每 ~4.4 秒闭合一下（scaleY 压扁眼睛组） ── */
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
/* ── 摇摆件：绿芽 / 旗子 / 光束 / 书签，轻轻左右摇 ── */
.mascot-sway {
  transform-box: fill-box;
  transform-origin: 50% 100%;
  animation: mascot-sway 3.4s ease-in-out infinite alternate;
}
@keyframes mascot-sway {
  from { transform: rotate(-7deg); }
  to { transform: rotate(7deg); }
}
/* 旗子从桅杆处挥（左缘中点），书签从顶部垂下摆（顶部中点） */
.mascot-sway-flag { transform-origin: 0% 50%; }
.mascot-sway-top { transform-origin: 50% 0%; }
/* 打招呼时摇摆件挥得更快、幅度更大 */
.mood-wave .mascot-sway { animation: mascot-wave-sway 0.45s ease-in-out infinite alternate; }
@keyframes mascot-wave-sway {
  from { transform: rotate(-12deg); }
  to { transform: rotate(12deg); }
}

/* ── 笑容：happy / celebrate 时换成大笑（填充月牙） ── */
.mascot-smile-big { display: none; }
.mood-happy .mascot-smile,
.mood-celebrate .mascot-smile { display: none; }
.mood-happy .mascot-smile-big,
.mood-celebrate .mascot-smile-big { display: block; }

/* ── 思考：头顶三小点轮流亮 ── */
.mascot-think { display: none; }
.mood-thinking .mascot-think { display: block; }
.mood-thinking .think-dot { animation: mascot-dot 1.2s ease-in-out infinite; }
.mood-thinking .dot-2 { animation-delay: 0.2s; }
.mood-thinking .dot-3 { animation-delay: 0.4s; }
@keyframes mascot-dot {
  0%, 100% { opacity: 0.35; }
  50% { opacity: 1; }
}

/* ── 打瞌睡：睁眼组藏起来，闭眼弧线显示；一个 Z 慢慢往上飘 ── */
.mascot-eyes-closed { display: none; }
.ai-mascot.sleeping .mascot-eyes { display: none; }
.ai-mascot.sleeping .mascot-eyes-closed { display: block; }
.ai-mascot.sleeping .mascot-sway { animation-duration: 6s; }
.mascot-zzz { display: none; transform-box: fill-box; transform-origin: center; }
.mood-sleep .mascot-zzz { display: block; animation: mascot-zzz-rise 2.8s ease-in infinite; }
@keyframes mascot-zzz-rise {
  0% { opacity: 0; transform: translateY(4px) scale(0.8); }
  30% { opacity: 1; }
  100% { opacity: 0; transform: translateY(-8px) scale(1.05); }
}

/* ── 星星：happy 闪 1 颗，celebrate 闪 3 颗 ── */
.mascot-sparkle { display: none; transform-box: fill-box; transform-origin: center; }
.mood-happy .sparkle-1 { display: block; animation: mascot-twinkle 0.9s ease-in-out infinite; }
.mood-celebrate .mascot-sparkle { display: block; animation: mascot-twinkle 0.8s ease-in-out infinite; }
.mood-celebrate .sparkle-2 { animation-delay: 0.25s; }
.mood-celebrate .sparkle-3 { animation-delay: 0.5s; }
@keyframes mascot-twinkle {
  0%, 100% { opacity: 0.35; transform: scale(0.6); }
  50% { opacity: 1; transform: scale(1.15); }
}

/* 动效减弱偏好：全部动画停掉，形象保持静态 */
@media (prefers-reduced-motion: reduce) {
  .mascot-bob, .mascot-eyes, .mascot-sway,
  .mood-thinking .think-dot, .mood-sleep .mascot-zzz,
  .mood-happy .sparkle-1, .mood-celebrate .mascot-sparkle { animation: none; }
}
</style>
