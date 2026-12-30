<!-- 学习统计（移动端「我的」下钻页）：阅读时长 + 90 天热力图 + 复习数据 -->
<template>
  <div class="st-page">
    <div class="st-head">
      <button class="st-back" type="button" @click="$router.back()" :aria-label="$t('返回')">←</button>
      <h1 class="st-title">{{ $t('学习统计') }}</h1>
    </div>

    <div v-if="loading" class="st-state">{{ $t('加载中…') }}</div>
    <div v-else-if="loadError" class="st-state">
      <p>{{ $t('学习统计没加载出来，你的记录都在，不代表没有数据。') }}</p>
      <button type="button" class="st-retry" @click="load()">{{ $t('重新加载') }}</button>
    </div>

    <!-- 零数据引导：什么都没读过时不留一页空白 -->
    <EmptyState v-else-if="isEmpty" icon="chart" :title="$t('还没有学习记录')" :text="$t('读一篇笔记，这里就开始有你的足迹了。')" :cta-text="$t('去读一篇笔记')" @cta="$router.push('/zhiyu/docs')" />

    <!-- 本周对比（P2-27）：本周 vs 上周；上周无数据时只显示本周数字 + “暂无对比” -->
    <section v-if="compare && !loading && !loadError" class="st-block">
      <h2 class="st-h2">{{ $t('本周对比') }}</h2>
      <div class="st-grid">
        <div class="st-cell">
          <b>{{ compare.this_week.read_docs }}</b><span>{{ $t('本周阅读篇数') }}</span>
          <i class="st-delta" :class="deltaClass(compare.this_week.read_docs - compare.last_week.read_docs)">{{ deltaText(compare.this_week.read_docs - compare.last_week.read_docs) }}</i>
        </div>
        <div class="st-cell">
          <b>{{ compare.this_week.read_minutes }}</b><span>{{ $t('本周阅读分钟') }}</span>
          <i class="st-delta" :class="deltaClass(compare.this_week.read_minutes - compare.last_week.read_minutes)">{{ deltaText(compare.this_week.read_minutes - compare.last_week.read_minutes) }}</i>
        </div>
        <div class="st-cell">
          <b>{{ compare.this_week.new_notes }}</b><span>{{ $t('本周新增笔记') }}</span>
          <i class="st-delta" :class="deltaClass(compare.this_week.new_notes - compare.last_week.new_notes)">{{ deltaText(compare.this_week.new_notes - compare.last_week.new_notes) }}</i>
        </div>
        <div class="st-cell">
          <b>{{ compare.this_week.reviews_done }}</b><span>{{ $t('本周复习完成') }}</span>
          <i class="st-delta" :class="deltaClass(compare.this_week.reviews_done - compare.last_week.reviews_done)">{{ deltaText(compare.this_week.reviews_done - compare.last_week.reviews_done) }}</i>
        </div>
      </div>
      <p class="st-compare-hint">{{compare.has_compare ? $t('与上周相比 · 本周从 {a} 开始', { a: compare.week_start }) : $t('上周暂无数据，暂无对比')}}</p>
    </section>

    <!-- 复习 -->
    <section v-if="!loading && !loadError" class="st-block">
      <h2 class="st-h2">{{ $t('复习') }}</h2>
      <p v-if="!statsKnown" class="st-compare-hint">{{ $t('复习数据没加载出来，下面的数字先不算数。') }}<button type="button" class="st-retry" @click="load()">{{ $t('重新加载') }}</button></p>
      <div class="st-grid">
        <div class="st-cell">
          <b>{{ statsKnown ? (stats.streak || 0) : '—' }}</b><span>{{ $t('连续天数') }}</span>
        </div>
        <div class="st-cell">
          <b>{{ statsKnown ? (stats.done_today || 0) : '—' }}</b><span>{{ $t('今日已复习') }}</span>
        </div>
        <div class="st-cell">
          <b>{{ statsKnown ? (stats.due || 0) : '—' }}</b><span>{{ $t('待复习') }}</span>
        </div>
        <div class="st-cell">
          <b>{{ statsKnown ? (stats.reviewed_total || 0) : '—' }}</b><span>{{ $t('累计复习') }}</span>
        </div>
      </div>
    </section>

    <!-- 阅读 -->
    <section v-if="!loading && !loadError" class="st-block st-reading">
      <h2 class="st-h2">{{ $t('阅读') }}</h2>
      <p v-if="!heatKnown" class="st-compare-hint">{{ $t('阅读记录没加载出来，下面的时长与热力图先不算数。') }}<button type="button" class="st-retry" @click="load()">{{ $t('重新加载') }}</button></p>
      <div class="st-grid">
        <div class="st-cell">
          <b>{{ heatKnown ? readMinutes : '—' }}</b><span>{{ $t('近 90 天分钟') }}</span>
        </div>
        <div class="st-cell">
          <b>{{ heatKnown ? activeDays : '—' }}</b><span>{{ $t('有阅读的天数') }}</span>
        </div>
      </div>

      <div class="st-heat" ref="heatWrap" tabindex="0" role="img" :aria-label="$t('最近 90 天阅读强度：有阅读 {a} 天，共 {b} 分钟', { a: activeDays, b: readMinutes })" @mouseleave="heatTip = null">
        <div v-for="(d, i) in heat" :key="i" class="st-dot" aria-hidden="true" :class="'lv' + d.level"
             @mouseenter="(e) => showHeatTip(e, d)" @click="(e) => showHeatTip(e, d)" />
        <div v-if="heatTip" class="st-tip" :style="{ left: heatTip.x + 'px', top: heatTip.y + 'px' }">{{ heatTip.text }}</div>
      </div>
      <p class="st-heat-hint">{{ $t('最近 90 天阅读强度') }}</p>
      <div class="st-legend">
        <span>{{ $t('少') }}</span>
        <i class="st-dot lv0" /><i class="st-dot lv1" /><i class="st-dot lv2" /><i class="st-dot lv3" /><i class="st-dot lv4" />
        <span>{{ $t('多') }}</span>
      </div>
    </section>

    <!-- 图表（批次12）：数字卡片在上，图表在下；没数据时图内显示“暂无数据”，不留空白图 -->
    <section v-if="!isEmpty && !loading && !loadError" class="st-block st-charts">
      <h2 class="st-h2">{{ $t('阅读趋势') }}</h2>
      <div ref="trendRef" class="st-chart st-chart-trend" />
      <div class="st-charts-2col">
        <div class="st-chart-col">
          <h2 class="st-h2">{{ $t('复习完成') }}</h2>
          <div ref="reviewRef" class="st-chart st-chart-donut" />
          <p class="st-chart-cap">{{ $t('本周已完成 {a} 篇 · 待复习 {b} 篇', { a: compare?.this_week.reviews_done || 0, b: statsKnown ? (stats.due || 0) : '—' }) }}</p>
        </div>
        <div class="st-chart-col">
          <h2 class="st-h2">{{ $t('分类分布') }}</h2>
          <div ref="catRef" class="st-chart st-chart-donut" />
          <p class="st-chart-cap">{{ $t('共 {a} 篇笔记', { a: catTotal }) }}</p>
        </div>
      </div>
    </section>
  </div>
</template>

<script setup>
import { t as tr } from '@/i18n/index.js'
import { ref, computed, onMounted, onUnmounted, nextTick } from 'vue'
import * as echarts from 'echarts/core'
import { LineChart, PieChart } from 'echarts/charts'
import { GridComponent, TooltipComponent, LegendComponent, GraphicComponent, TitleComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import api from '@/utils/api.js'
import EmptyState from '@/components/EmptyState.vue'

// 与 AdminPanel.vue 同一套引入方式，不引新库
echarts.use([LineChart, PieChart, GridComponent, TooltipComponent, LegendComponent, GraphicComponent, TitleComponent, CanvasRenderer])

const stats = ref({ due: 0, done_today: 0, streak: 0, reviewed_total: 0 })
const raw = ref([])
const compare = ref(null)
const catRows = ref([]) // 我的全部笔记（仅取 type 做分类聚合）
const loading = ref(true)
const loaded = ref(false)
const loadError = ref(false)
// 单块已知标记：某接口挂了该块显示「—/没加载出来」，不装假 0，
// 也不误报「还没有学习记录」
const statsKnown = ref(false)
const heatKnown = ref(false)

// 对比涨跌：只显示真实差值；上周无数据时显示“暂无对比”，不编数字
const deltaText = (d) => {
  if (!compare.value?.has_compare) return tr('暂无对比')
  if (d > 0) return '↑ +' + d
  if (d < 0) return '↓ ' + d
  return tr('— 持平')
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
  loaded.value && statsKnown.value && heatKnown.value &&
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
  return tr('{a}月{b}日', { a: parseInt(m, 10), b: parseInt(d, 10) })
}
const showHeatTip = (e, d) => {
  const wrap = heatWrap.value
  const el = e.currentTarget
  if (!wrap || !el) return
  const wr = wrap.getBoundingClientRect()
  const r = el.getBoundingClientRect()
  const x = Math.max(48, Math.min(wr.width - 48, r.left - wr.left + r.width / 2))
  heatTip.value = { x, y: r.top - wr.top - 8, text: tr('{a} · {b}', { a: fmtHeatDate(d.date), b: d.minutes > 0 ? tr('阅读 {a} 分钟', { a: d.minutes }) : tr('未阅读') }) }
}

// ── 图表（批次12）──
// ECharts 跑在 canvas 里不解析 CSS 变量，渲染时用 getComputedStyle 把当前
// 主题变量读成真实色值再喂给它（与 AdminPanel 同口径）；此前写死暖纸深棕，
// 玄黑下图表文字/轴线看不清。系列色取中间明度，浅底深底都看得清。
function chartColors() {
  const cs = getComputedStyle(document.documentElement)
  const cv = (name, fallback) => cs.getPropertyValue(name).trim() || fallback
  const brand = cv('--brand-1', '#26292e')
  return {
    INK: cv('--text1', '#26292e'),
    MUTED: cv('--text2', '#5c5c60'),
    HAIRLINE: cv('--border', 'rgba(26, 26, 28, .14)'),
    COPPER: brand,
    COPPER_LT: cv('--brand-2', '#555b63'),
    OLIVE: '#3aa88f',
    TERRA: '#d96a4e',
    PIE_BORDER: cv('--card-bg', cv('--bg', '#ffffff')),
    CAT_COLORS: [brand, '#3aa88f', '#d96a4e', cv('--brand-2', '#555b63'), '#a8a85a', cv('--text2', '#5c5c60'), '#d9a05b'],
  }
}

// 阅读趋势：热力图 90 天数据取近 30 天，每日阅读分钟
const trend30 = computed(() => heat.value.slice(-30))
const hasTrend = computed(() => trend30.value.some(d => d.minutes > 0))
// 复习完成：本周已完成（/stats/compare）vs 待复习（/review/stats），两处现有接口拼出来，不新增后端接口
const reviewDone = computed(() => compare.value?.this_week.reviews_done || 0)
const reviewDue = computed(() => stats.value.due || 0)
const reviewRate = computed(() => {
  const total = reviewDone.value + reviewDue.value
  return total ? Math.round((reviewDone.value / total) * 100) : 0
})
// 分类分布：GET /api/docs?scope=mine 全量取回后按 type 聚合，前 6 名 + 其他
const catData = computed(() => {
  const counts = {}
  catRows.value.forEach(d => { const t = (d.type || tr('未分类')).trim() || tr('未分类'); counts[t] = (counts[t] || 0) + 1 })
  const arr = Object.entries(counts).map(([name, value]) => ({ name, value })).sort((a, b) => b.value - a.value)
  if (arr.length <= 6) return arr
  const top = arr.slice(0, 6)
  const rest = arr.slice(6).reduce((a, x) => a + x.value, 0)
  return [...top, { name: tr('其他'), value: rest }]
})
const catTotal = computed(() => catRows.value.length)

const trendRef = ref(null)
const reviewRef = ref(null)
const catRef = ref(null)
let trendChart = null
let reviewChart = null
let catChart = null
function resizeCharts() { trendChart?.resize(); reviewChart?.resize(); catChart?.resize() }
function initCharts() {
  if (trendRef.value && !trendChart) trendChart = echarts.init(trendRef.value)
  if (reviewRef.value && !reviewChart) reviewChart = echarts.init(reviewRef.value)
  if (catRef.value && !catChart) catChart = echarts.init(catRef.value)
  if (trendChart || reviewChart || catChart) window.addEventListener('resize', resizeCharts)
}
function renderCharts() {
  if (!trendChart && !reviewChart && !catChart) return
  const { INK, MUTED, HAIRLINE, COPPER, COPPER_LT, OLIVE, PIE_BORDER, CAT_COLORS } = chartColors()
  try {
    if (trendChart) {
      const days = trend30.value.map(d => d.date.slice(5))
      trendChart.setOption({
        tooltip: { trigger: 'axis', formatter: (ps) => tr('{a}<br/>阅读 {b} 分钟', { a: ps[0].name, b: ps[0].value }) },
        graphic: hasTrend.value ? [] : [{ type: 'text', left: 'center', top: 'middle', style: { text: tr('近 30 天暂无阅读数据'), fill: MUTED, fontSize: 13 } }],
        grid: { left: 34, right: 12, top: 12, bottom: 4 },
        xAxis: { type: 'category', boundaryGap: false, data: days, axisLabel: { color: MUTED, interval: 2 }, axisLine: { lineStyle: { color: HAIRLINE } } },
        yAxis: { type: 'value', minInterval: 1, axisLabel: { color: MUTED }, splitLine: { lineStyle: { color: HAIRLINE } } },
        series: [{
          name: tr('阅读分钟'), type: 'line', smooth: true, symbol: 'none',
          data: trend30.value.map(d => d.minutes),
          lineStyle: { color: COPPER, width: 2 },
          itemStyle: { color: COPPER },
          areaStyle: { opacity: .08, color: COPPER },
        }],
      })
    }
    if (reviewChart) {
      const total = reviewDone.value + reviewDue.value
      reviewChart.setOption({
        tooltip: { trigger: 'item', formatter: tr('{b}: {c} 篇（{d}%）') },
        title: total ? {
          text: reviewRate.value + '%', subtext: tr('本周完成率'),
          left: 'center', top: '34%',
          textStyle: { fontSize: 22, fontWeight: 700, color: INK },
          subtextStyle: { fontSize: 12, color: MUTED },
        } : undefined,
        legend: { bottom: 0, textStyle: { color: MUTED } },
        graphic: total ? [] : [{ type: 'text', left: 'center', top: 'middle', style: { text: tr('暂无复习数据'), fill: MUTED, fontSize: 13 } }],
        series: [{
          type: 'pie', radius: ['46%', '68%'], center: ['50%', '44%'],
          itemStyle: { borderRadius: 6, borderColor: PIE_BORDER, borderWidth: 2 },
          label: { show: false },
          emphasis: { scale: true, scaleSize: 8, label: { show: true, fontSize: 14, fontWeight: 700, formatter: tr('{b} {c} 篇') } },
          data: [
            { value: reviewDone.value, name: tr('本周已完成'), itemStyle: { color: OLIVE } },
            { value: reviewDue.value, name: tr('待复习'), itemStyle: { color: COPPER_LT } },
          ],
        }],
      })
    }
    if (catChart) {
      catChart.setOption({
        tooltip: { trigger: 'item', formatter: tr('{b}: {c} 篇（{d}%）') },
        legend: { bottom: 0, textStyle: { color: MUTED } },
        graphic: catData.value.length ? [] : [{ type: 'text', left: 'center', top: 'middle', style: { text: tr('暂无笔记分类数据'), fill: MUTED, fontSize: 13 } }],
        series: [{
          type: 'pie', radius: ['42%', '68%'], center: ['50%', '44%'],
          itemStyle: { borderRadius: 6, borderColor: PIE_BORDER, borderWidth: 2 },
          label: { show: false },
          emphasis: { scale: true, scaleSize: 8, label: { show: true, fontSize: 14, fontWeight: 700, formatter: tr('{b} {c} 篇') } },
          data: catData.value.map((d, i) => ({ ...d, itemStyle: { color: CAT_COLORS[i % CAT_COLORS.length] } })),
        }],
      })
    }
  } catch (e) { console.error('图表渲染失败', e) }
}

async function load(quiet = false) {
  // 首次/重试走整页加载；回前台/断网恢复静默重拉，失败留旧数据不装空。
  // 四个接口全失败才算加载失败明说；单个失败该块留旧/空态，不整页判死。
  if (!quiet || !loaded.value) loading.value = true
  let okCount = 0
  try {
    const r = await api.get('/review/stats')
    stats.value = r.data || stats.value; statsKnown.value = true; okCount++
  } catch (e) { /* 单块失败不整页判死 */ }
  try {
    const h = await api.get('/user/heatmap')
    raw.value = h.data?.data || []; heatKnown.value = true; okCount++
  } catch (e) { /* 同上 */ }
  try {
    const c = await api.get('/stats/compare')
    compare.value = c.data || null; okCount++
  } catch (e) { /* 对比卡片不渲染 */ }
  try {
    const d = await api.get('/docs', { params: { scope: 'mine' } })
    catRows.value = Array.isArray(d.data) ? d.data : []; okCount++
  } catch (e) { /* 分类图显示空状态 */ }
  if (okCount > 0) { loaded.value = true; loadError.value = false }
  else if (!loaded.value) loadError.value = true
  loading.value = false
  await nextTick()
  initCharts()
  renderCharts()
}
const onVis = () => { if (!document.hidden) load(true) }
const onNet = () => load(true)
// 切主题后图表色跟随：data-theme 变了就按新主题变量重绘
let themeObs = null
onMounted(() => {
  load()
  window.addEventListener('zhiyu:net-recovered', onNet)
  document.addEventListener('visibilitychange', onVis)
  themeObs = new MutationObserver(() => renderCharts())
  themeObs.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] })
})

onUnmounted(() => {
  window.removeEventListener('zhiyu:net-recovered', onNet)
  document.removeEventListener('visibilitychange', onVis)
  themeObs?.disconnect()
  window.removeEventListener('resize', resizeCharts)
  trendChart?.dispose(); reviewChart?.dispose(); catChart?.dispose()
  trendChart = reviewChart = catChart = null
})
</script>

<style scoped>
/* 批次12：去白卡片——内容直接铺暖纸底，区块之间细分隔线；
   容器与 Profile 页对齐：1060 → 1400（≥1440px）→ 1640（≥1760px） */
.st-page { padding: var(--page-pad-top) 32px 40px; max-width: 1060px; margin: 0 auto; box-sizing: border-box; }
@media (min-width: 1440px) { .st-page { max-width: 1400px; } }
@media (min-width: 1760px) { .st-page { max-width: 1640px; } }
.st-head { display: flex; align-items: center; gap: 10px; margin-bottom: var(--sp-4); }
.st-back { border: none; background: transparent; font-size: 18px; color: var(--text1); cursor: pointer; padding: 2px var(--sp-1); min-width: 40px; min-height: 40px; }
.st-title { margin: 0; font-size: 17px; font-weight: var(--fw-xbold); color: var(--text1); }
.st-state { text-align: center; padding: 28px 0; color: var(--text2); display: flex; flex-direction: column; align-items: center; gap: 14px; }
.st-retry { border: 1px solid var(--border); background: transparent; color: var(--text1); border-radius: 999px; padding: 7px 18px; min-height: 40px; cursor: pointer; font-size: var(--fs-sm); font-family: inherit; }

.st-block { margin-bottom: var(--sp-4); padding-bottom: var(--sp-4); border-bottom: 1px solid var(--border); }
.st-block:last-child { border-bottom: none; }
.st-h2 { margin: 0 0 var(--sp-2) 2px; font-size: var(--fs-md); font-weight: var(--fw-bold); color: var(--text2); letter-spacing: .5px; }

/* 数字组收拢：单格封顶 148px、左对齐聚拢，不再被 1640px 宽容器拉散成四列大空地；
   窄屏时 minmax(0,148px) 会自动缩到与 1fr 同宽，手机表现不变 */
.st-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 148px));
  justify-content: start;
  gap: 6px 28px;
}
.st-cell {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 2px;
  padding: 10px 2px;
  border: none;
  border-radius: 0;
  background: transparent;
}
.st-cell b { font-size: 19px; font-weight: var(--fw-xbold); color: var(--text1); white-space: nowrap; }
.st-cell span { font-size: 10.5px; color: var(--text2); text-align: center; }
/* 对比涨跌：铜棕表示上升，灰色表示下降/持平；数字不换行 */
.st-delta { font-style: normal; font-size: var(--fs-xs); color: var(--text2); text-align: center; font-variant-numeric: tabular-nums; }
.st-delta.up { color: var(--brand-1); font-weight: var(--fw-bold); }
.st-compare-hint { margin: 10px 2px 0; font-size: var(--fs-xs); color: var(--text2); }
/* 阅读那一组是两列（用 class 定，不用 nth-of-type，前面插对比卡片也不错位）；单格同样封顶 148px 收拢 */
.st-block.st-reading .st-grid { grid-template-columns: repeat(2, minmax(0, 148px)); }
/* 阅读那一组是两列（上面 .st-reading 规则已定） */

.st-heat {
  position: relative;
  display: grid;
  grid-template-columns: repeat(15, 1fr);
  gap: var(--sp-1);
  margin-top: 10px;
}
/* 悬停提示：深棕气泡，划过格子立刻出现（代替系统 title） */
.st-tip {
  position: absolute;
  transform: translate(-50%, -100%);
  background: rgba(43, 33, 24, .94);
  color: #f5efe2;
  font-size: var(--fs-sm);
  line-height: 1;
  white-space: nowrap;
  padding: 7px 10px;
  border-radius: var(--r-sm);
  pointer-events: none;
  box-shadow: 0 6px 18px rgba(0, 0, 0, .25);
  z-index: 5;
}
.st-dot {
  aspect-ratio: 1;
  border-radius: var(--r-xs);
  background: color-mix(in srgb, var(--border) 60%, transparent);
}
.st-dot.lv1 { background: color-mix(in srgb, var(--brand-1, #3b82f6) 28%, transparent); }
.st-dot.lv2 { background: color-mix(in srgb, var(--brand-1, #3b82f6) 50%, transparent); }
.st-dot.lv3 { background: color-mix(in srgb, var(--brand-1, #3b82f6) 72%, transparent); }
.st-dot.lv4 { background: var(--brand-1, #3b82f6); }
.st-heat-hint { margin: 10px 2px 0; font-size: var(--fs-xs); color: var(--text2); }
.st-legend {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: var(--sp-1);
  margin-top: var(--sp-2);
  font-size: var(--fs-xs);
  color: var(--text2);
}
.st-legend .st-dot { width: 12px; height: 12px; aspect-ratio: auto; }

/* ── PC 宽屏：热力图改 GitHub 式紧凑格 ──
   15 列 × 13px 格 + 3px 间距 = 整图 237px 宽，fit-content 收拢后居中；
   标题和图例也居中对齐到图下方。配色分档（.lv0–lv4）原样不动，只改尺寸布局。
   窄屏（<901px）不进这条规则，保持原有流式 1fr 格子不变。 */
@media (min-width: 901px) {
  .st-heat {
    grid-template-columns: repeat(15, 13px);
    gap: 3px;
    width: fit-content;
    margin: 10px auto 0;
  }
  .st-heat .st-dot { border-radius: 2px; }
  .st-heat-hint { text-align: center; }
  .st-legend { justify-content: center; }
}

/* ── 图表（批次12）── */
.st-chart { width: 100%; }
.st-chart-trend { height: 240px; }
.st-chart-donut { height: 260px; }
.st-charts-2col { display: grid; grid-template-columns: 1fr 1fr; gap: var(--sp-2) var(--sp-8); margin-top: 20px; }
.st-chart-col { min-width: 0; }
.st-chart-cap { margin: 2px 2px 0; font-size: 11.5px; color: var(--text2); text-align: center; }

/* ── P1-2：基础断点 ── */
@media (max-width: 900px) {
  .st-page { padding-left: var(--sp-3); padding-right: var(--sp-3); }
  .st-charts-2col { grid-template-columns: 1fr; gap: var(--sp-4); }
}
@media (max-width: 480px) {
  .st-grid { gap: 6px; }
  .st-cell { padding: var(--sp-2) 2px; }
  .st-cell b { font-size: 17px; }
  .st-heat { gap: 3px; }
  .st-chart-trend { height: 200px; }
  .st-chart-donut { height: 240px; }
}
/* 触屏：返回键点按区垫到 44px（视觉图标不变） */
@media (hover: none) and (pointer: coarse) {
  .st-back { min-width: 44px; min-height: 44px; }
}
</style>
