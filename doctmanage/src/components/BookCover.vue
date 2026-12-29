<!-- 书封面（力扣 LeetBook 式）：有上传封面就显示图片，没有就按分类配色生成一个衬线标题封面 -->
<template>
  <div class="book-cover" :class="'size-' + size" :style="coverStyle">
    <img loading="lazy" decoding="async" v-if="doc.cover && !imgBroken" :src="coverUrl(doc.cover)" alt="" @error="imgBroken = true" />
    <template v-else>
      <span class="bc-title">{{ doc.title || '未命名' }}</span>
      <span class="bc-type">{{ doc.type || '笔记' }}</span>
    </template>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import { thumbUrl } from '@/utils/thumb.js'

const props = defineProps({
  doc: { type: Object, required: true },
  size: { type: String, default: 'sm' }, // sm | lg
})

// 分类配色：暖纸系 + 几个区分度高的颜色，按分类名哈希取
const PALETTE = ['#b4442c', '#8a6d3b', '#5b7a5e', '#4a6b8a', '#7a5a8a', '#a06a3b', '#3e6b6b', '#96505a']
const color = computed(() => {
  const t = String(props.doc.type || '笔记')
  let h = 0
  for (const ch of t) h = (h * 31 + ch.charCodeAt(0)) >>> 0
  return PALETTE[h % PALETTE.length]
})
const coverStyle = computed(() => ({ '--bc-bg': color.value }))

const imgBroken = ref(false)
function coverUrl(u) {
  if (!u) return ''
  const url = (u.startsWith('http') || u.startsWith('/')) ? u : '/uploads/' + u
  return thumbUrl(url, props.size === 'lg' ? 640 : 320)
}
</script>

<style scoped>
.book-cover {
  flex-shrink: 0;
  position: relative;
  overflow: hidden;
  border-radius: 6px;
  background: var(--bc-bg);
  color: #fff;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  padding: var(--sp-2) 7px 7px;
  box-shadow: 0 2px 8px rgba(0, 0, 0, .18);
}
.book-cover::before {
  /* 书脊线 */
  content: '';
  position: absolute;
  left: 0; top: 0; bottom: 0;
  width: 3px;
  background: rgba(255, 255, 255, .28);
}
.book-cover img {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  object-fit: cover;
}
.size-sm { width: 42px; height: 56px; }
.size-lg { width: 76px; height: 102px; padding: var(--sp-3) 10px 10px; }
.bc-title {
  font-family: var(--font-display);
  font-weight: var(--fw-bold);
  line-height: 1.35;
  display: -webkit-box;
  -webkit-line-clamp: 3;
  -webkit-box-orient: vertical;
  overflow: hidden;
  word-break: break-all;
}
.size-sm .bc-title { font-size: 10px; }
.size-lg .bc-title { font-size: 14px; }
.bc-type {
  font-size: 9px;
  opacity: .85;
  letter-spacing: .08em;
}
.size-lg .bc-type { font-size: 10.5px; }
</style>
