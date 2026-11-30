<!-- 学习统计（移动端「我的」下钻页）：阅读时长 + 90 天热力图 + 复习数据 -->
<template>
  <div class="st-page">
    <div class="st-head">
      <button class="st-back" type="button" @click="$router.back()">←</button>
      <h1 class="st-title">学习统计</h1>
    </div>

    <!-- 零数据引导：什么都没读过时不留一页空白 -->
    <EmptyState v-if="isEmpty" icon="chart" title="还没有学习记录" text="读一篇笔记，这里就开始有你的足迹了。" cta-text="去读一篇笔记" @cta="$router.push('/zhiyu/docs')" />

    <!-- 本周对比（P2-27）：本周 vs 上周；上周无数据时只显示本周数字 + “暂无对比” -->
    <section v-if="compare" class="st-block">
      <h2 class="st-h2">本周对比</h2>
      <div class="st-grid">
        <div class="st-cell">
          <b>{{ compare.this_week.read_docs }}</b><span>本周阅读篇数</span>
          <i class="st-delta" :class="deltaClass(compare.this_week.read_docs - compare.last_week.read_docs)">{{ deltaText(compare.this_week.read_docs - compare.last_week.read_docs) }}</i>
        </div>
        <div class="st-cell">
          <b>{{ compare.this_week.read_minutes }}</b><span>本周阅读分钟</span>
          <i class="st-delta" :class="deltaClass(compare.this_week.read_minutes - compare.last_week.read_minutes)">{{ deltaText(compare.this_week.read_minutes - compare.last_week.read_minutes) }}</i>
        </div>
        <div class="st-cell">
          <b>{{ compare.this_week.new_notes }}</b><span>本周新增笔记</span>
          <i class="st-delta" :class="deltaClass(compare.this_week.new_notes - compare.last_week.new_notes)">{{ deltaText(compare.this_week.new_notes - compare.last_week.new_notes) }}</i>
        </div>
        <div class="st-cell">
          <b>{{ compare.this_week.reviews_done }}</b><span>本周复习完成</span>
          <i class="st-delta" :class="deltaClass(compare.this_week.reviews_done - compare.last_week.reviews_done)">{{ deltaText(compare.this_week.reviews_done - compare.last_week.reviews_done) }}</i>
        </div>
      </div>
      <p class="st-compare-hint">{{ compare.has_compare ? '与上周相比 · 本周从 ' + compare.week_start + ' 开始' : '上周暂无数据，暂无对比' }}</p>
    </section>

    <!-- 复习 -->
    <section class="st-block">
      <h2 class="st-h2">复习</h2>
      <div class="st-grid">
        <div class="st-cell">
          <b>{{ stats.streak || 0 }}</b><span>连续天数</span>
        </div>
        <div class="st-cell">
          <b>{{ stats.done_today || 0 }}</b><span>今日已复习</span>
        </div>
        <div class="st-cell">
          <b>{{ stats.due || 0 }}</b><span>待复习</span>
        </div>
        <div class="st-cell">
          <b>{{ stats.reviewed_total || 0 }}</b><span>累计复习</span>
        </div>
      </div>
    </section>

    <!-- 阅读 -->
    <section class="st-block st-reading">
      <h2 class="st-h2">阅读</h2>
      <div class="st-grid">
        <div class="st-cell">
          <b>{{ readMinutes }}</b><span>近 90 天分钟</span>
        </div>
        <div class="st-cell">
          <b>{{ activeDays }}</b><span>有阅读的天数</span>
        </div>
      </div>

      <div class="st-heat" ref="heatWrap" @mouseleave="heatTip = null">
        <div v-for="(d, i) in heat" :key="i" class="st-dot" :class="'lv' + d.level"
             @mouseenter="(e) => showHeatTip(e, d)" @click="(e) => showHeatTip(e, d)" />
        <div v-if="heatTip" class="st-tip" :style="{ left: heatTip.x + 'px', top: heatTip.y + 'px' }">{{ heatTip.text }}</div>
      </div>
      <p class="st-heat-hint">最近 90 天阅读强度</p>
      <div class="st-legend">
        <span>少</span>
        <i class="st-dot lv0" /><i class="st-dot lv1" /><i class="st-dot lv2" /><i class="st-dot lv3" /><i class="st-dot lv4" />
        <span>多</span>
      </div>
    </section>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import api from '@/utils/api.js'
import EmptyState from '@/components/EmptyState.vue'

const stats = ref({ due: 0, done_today: 0, streak: 0, reviewed_total: 0 })
const raw = ref([])
const compare = ref(null)

// 对比涨跌：只显示真实差值；上周无数据时显示“暂无对比”，不编数字
const deltaText = (d) => {
  if (!compare.value?.has_compare) return '暂无对比'
  if (d > 0) return '↑ +' + d
  if (d < 0) return '↓ ' + d
  return '— 持平'
}
const deltaClass = (d) => {
  if (!compare.value?.has_compare) return ''
  return d > 0 ? 'up' : d < 0 ? 'down' : 'flat'
}

const readMinutes = computed(() =>
  Math.round(raw.value.reduce((a, x) => a + (x.seconds || 0), 0) / 60))
const activeDays = computed(() => raw.value.filter(x => (x.seconds || 0) > 0).length)
// 零数据：没读过、没复习过，就显示引导而不是一页 0
const isEmpty = computed(() =>
  activeDays.value === 0 && (stats.value.reviewed_total || 0) === 0 && (stats.value.done_today || 0) === 0)

// 90 天热力图：把接口返回的稀疏数据铺平成逐日
const heat = computed(() => {
  const map = {}
  raw.value.forEach(x => { map[x.date] = x.seconds || 0 })
  const out = []
  const today = new Date()
  for (let i = 89; i >= 0; i--) {
    const d = new Date(today)
    d.setDate(d.getDate() - i)
    const key = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
    const secs = map[key] || 0
    const minutes = Math.round(secs / 60)
    let level = 0
    if (minutes > 0) level = 1
    if (minutes >= 10) level = 2
    if (minutes >= 30) level = 3
    if (minutes >= 60) level = 4
    out.push({ date: key, minutes, level })
  }
  return out
})
// 热力图悬停提示：鼠标划过格子立刻显示日期 + 当天阅读分钟（代替系统 title，出现更快、样式统一）；点按也显示，方便触屏
const heatWrap = ref(null)
const heatTip = ref(null)
const fmtHeatDate = (key) => {
  const [, m, d] = key.split('-')
  return `${parseInt(m, 10)}月${parseInt(d, 10)}日`
}
const showHeatTip = (e, d) => {
  const wrap = heatWrap.value
  const el = e.currentTarget
  if (!wrap || !el) return
  const wr = wrap.getBoundingClientRect()
  const r = el.getBoundingClientRect()
  const x = Math.max(48, Math.min(wr.width - 48, r.left - wr.left + r.width / 2))
  heatTip.value = { x, y: r.top - wr.top - 8, text: `${fmtHeatDate(d.date)} · ${d.minutes > 0 ? '阅读 ' + d.minutes + ' 分钟' : '未阅读'}` }
}

onMounted(async () => {
  try {
    const r = await api.get('/review/stats')
    stats.value = r.data || stats.value
  } catch (e) { /* 忽略 */ }
  try {
    const h = await api.get('/user/heatmap')
    raw.value = h.data?.data || []
  } catch (e) { /* 忽略 */ }
  try {
    const c = await api.get('/stats/compare')
    compare.value = c.data || null
  } catch (e) { /* 忽略：对比卡片不渲染 */ }
})
</script>

<style scoped>
.st-page { padding: var(--page-pad-top) 14px 76px; max-width: var(--content-narrow); margin: 0 auto; }
.st-head { display: flex; align-items: center; gap: 10px; margin-bottom: 16px; }
.st-back { border: none; background: transparent; font-size: 18px; color: var(--text1); cursor: pointer; padding: 2px 4px; }
.st-title { margin: 0; font-size: var(--title-sm); font-weight: 800; color: var(--text1); }

.st-block { margin-bottom: 20px; }
.st-h2 { margin: 0 0 10px 2px; font-size: 13px; font-weight: 700; color: var(--text2); letter-spacing: .5px; }

.st-grid {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 8px;
}
.st-cell {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 4px;
  padding: 14px 4px;
  border: 1px solid var(--border);
  border-radius: 14px;
  background: var(--bg-soft, #fff);
}
.st-cell b { font-size: 19px; font-weight: 800; color: var(--text1); white-space: nowrap; }
.st-cell span { font-size: 10.5px; color: var(--text2); text-align: center; }
/* 对比涨跌：铜棕表示上升，灰色表示下降/持平；数字不换行 */
.st-delta { font-style: normal; font-size: 11px; color: var(--text2); white-space: nowrap; font-variant-numeric: tabular-nums; }
.st-delta.up { color: var(--brand-1); font-weight: 700; }
.st-compare-hint { margin: 10px 2px 0; font-size: 11px; color: var(--text2); }
/* 阅读那一组是两列（用 class 定，不用 nth-of-type，前面插对比卡片也不错位） */
.st-block.st-reading .st-grid { grid-template-columns: repeat(2, 1fr); }
/* 阅读那一组是两列（上面 .st-reading 规则已定） */

.st-heat {
  position: relative;
  display: grid;
  grid-template-columns: repeat(15, 1fr);
  gap: 4px;
  margin-top: 14px;
}
/* 悬停提示：深棕气泡，划过格子立刻出现（代替系统 title） */
.st-tip {
  position: absolute;
  transform: translate(-50%, -100%);
  background: rgba(43, 33, 24, .94);
  color: #f5efe2;
  font-size: 12px;
  line-height: 1;
  white-space: nowrap;
  padding: 7px 10px;
  border-radius: 8px;
  pointer-events: none;
  box-shadow: 0 6px 18px rgba(0, 0, 0, .25);
  z-index: 5;
}
.st-dot {
  aspect-ratio: 1;
  border-radius: 4px;
  background: color-mix(in srgb, var(--border) 60%, transparent);
}
.st-dot.lv1 { background: color-mix(in srgb, var(--brand-1, #3b82f6) 28%, transparent); }
.st-dot.lv2 { background: color-mix(in srgb, var(--brand-1, #3b82f6) 50%, transparent); }
.st-dot.lv3 { background: color-mix(in srgb, var(--brand-1, #3b82f6) 72%, transparent); }
.st-dot.lv4 { background: var(--brand-1, #3b82f6); }
.st-heat-hint { margin: 10px 2px 0; font-size: 11px; color: var(--text2); }
.st-legend {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 4px;
  margin-top: 8px;
  font-size: 11px;
  color: var(--text2);
}
.st-legend .st-dot { width: 12px; height: 12px; aspect-ratio: auto; }

/* ── P1-2：基础断点 ── */
@media (max-width: 900px) {
  .st-page { padding-left: 12px; padding-right: 12px; }
}
@media (max-width: 480px) {
  .st-grid { gap: 6px; }
  .st-cell { padding: 12px 2px; }
  .st-cell b { font-size: 17px; }
  .st-heat { gap: 3px; }
}
/* 触屏：返回键点按区垫到 44px（视觉图标不变） */
@media (hover: none) and (pointer: coarse) {
  .st-back { min-width: 44px; min-height: 44px; }
}
</style>
