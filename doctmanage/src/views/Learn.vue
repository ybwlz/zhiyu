<!-- 工作台：中控台布局（侧栏 + 仪表盘图表 + 热力图） -->
<template>
  <div class="wb-console">
    <aside class="wb-side">
      <div class="wb-brand">⚡ 知屿工作台</div>
      <nav class="wb-nav">
        <button
          v-for="m in menus"
          :key="m.id"
          class="wb-nav-item"
          :class="{ on: mod === m.id }"
          type="button"
          @click="onMenu(m)"
        >{{ m.icon }} {{ m.label }}</button>
      </nav>
      <div class="wb-foot">
        <button class="wb-write-side" type="button" @click="quickWrite">✏️ 写笔记</button>
      </div>
    </aside>

    <main class="wb-main">
      <!-- 总览 -->
      <section v-show="mod === 'dash'">
        <div class="wb-head">
          <div>
            <p class="wb-date">{{ dateText }}</p>
            <h1 class="wb-title">总览</h1>
          </div>
        </div>

        <div class="stat-grid">
          <div class="stat-card"><div class="sc-icon">⏱</div><b>{{ today?.today_read_min ?? 0 }}</b><span>今日阅读（分）</span></div>
          <div class="stat-card"><div class="sc-icon">🤖</div><b>{{ today ? today.ai_used + '/' + today.ai_quota : '-' }}</b><span>AI 额度</span></div>
          <div class="stat-card"><div class="sc-icon">🪙</div><b>{{ today?.points ?? auth.user?.points ?? 0 }}</b><span>知屿币</span></div>
          <div class="stat-card warn" @click="mod = 'review'"><div class="sc-icon">🔁</div><b>{{ stats.due ?? 0 }}</b><span>待复习</span></div>
          <div class="stat-card"><div class="sc-icon">🔥</div><b>{{ stats.streak ?? 0 }}</b><span>连续复习</span></div>
        </div>

        <div class="chart-pair">
          <div class="trend-card wide">
            <h3>📈 近 7 天阅读（分钟）</h3>
            <div ref="readChartRef" class="echart-box"></div>
          </div>
          <div class="trend-card">
            <h3>🥧 我的笔记分类</h3>
            <div ref="pieChartRef" class="echart-box"></div>
          </div>
        </div>

        <div class="chart-pair">
          <div class="trend-card wide">
            <h3>📊 阅读热力图</h3>
            <div class="heat-grid">
              <span
                v-for="(c, i) in heatmap"
                :key="i"
                class="heat-cell"
                :style="{ background: heatColor(heatLevel(c.seconds)) }"
                :data-tip="c.date + '：' + Math.round(c.seconds / 60) + ' 分钟'"
              ></span>
            </div>
            <div class="heat-meta">近 90 天累计 {{ Math.round(heatTotal / 60) }} 分钟</div>
          </div>
          <div class="trend-card">
            <h3>⚡ 快捷入口</h3>
            <div class="quick-list">
              <button class="quick-item" type="button" @click="mod = 'review'">🔁 复习队列（{{ stats.due ?? 0 }}）</button>
              <button class="quick-item" type="button" @click="go('/zhiyu/daily')">❓ 每日一问</button>
              <button class="quick-item" type="button" @click="go('/zhiyu/topics')">💬 知屿话题</button>
              <button class="quick-item" type="button" @click="go('/zhiyu/admin')">📚 书房</button>
              <button class="quick-item" type="button" @click="go('/zhiyu/notes')">🌐 笔记广场</button>
            </div>
          </div>
        </div>

        <div class="dash-bottom">
          <div class="trend-card">
            <h3>📖 继续阅读</h3>
            <div v-if="lastRead" class="dash-row" @click="openDoc(lastRead)">
              <span class="dr-name ellipsis">{{ lastRead.title }}</span>
              <span class="ap-meta">打开 →</span>
            </div>
            <div v-else class="ap-meta" style="padding:12px 0">暂无阅读记录</div>
          </div>
          <div class="trend-card">
            <h3>❓ 今日一问</h3>
            <div v-if="dailyQ" class="dash-row" @click="go('/zhiyu/daily')">
              <span class="dr-name ellipsis">{{ dailyQ.title }}</span>
              <span class="ap-meta">{{ dailyQ.answer_count || 0 }} 答</span>
            </div>
            <div v-else class="ap-meta" style="padding:12px 0">今天还没有一问</div>
          </div>
        </div>
        <div class="dash-bottom" style="margin-top:14px">
          <div class="trend-card">
            <h3>⭐ 最近收藏</h3>
            <div v-for="f in favPreview" :key="f.id" class="dash-row" @click="openDoc(f)">
              <span class="dr-name ellipsis">{{ f.title }}</span>
              <span class="ap-meta">{{ f.type }}</span>
            </div>
            <div v-if="!favPreview.length" class="ap-meta" style="padding:12px 0">还没有收藏</div>
          </div>
          <div class="trend-card">
            <h3>💬 最新话题</h3>
            <div v-for="t in topicPreview" :key="t.id" class="dash-row" @click="go('/zhiyu/topics')">
              <span class="dr-name ellipsis">{{ t.title }}</span>
              <span class="ap-meta">👍 {{ t.likes_count || 0 }}</span>
            </div>
            <div v-if="!topicPreview.length" class="ap-meta" style="padding:12px 0">还没有话题</div>
          </div>
        </div>
      </section>

      <!-- 复习 -->
      <section v-show="mod === 'review'">
        <div class="wb-head"><h1 class="wb-title">待复习</h1></div>
        <div class="trend-card">
          <div v-if="reviewList.length">
            <div v-for="r in reviewList" :key="r.doc_id" class="dash-row" @click="openDoc(r)">
              <span class="dr-name ellipsis">{{ r.title }}</span>
              <span class="ap-meta">{{ r.excerpt }}</span>
            </div>
          </div>
          <div v-else class="ap-meta" style="padding:16px 0">暂无到期，去广场逛逛</div>
          <button class="more-btn" type="button" @click="go('/zhiyu/review')">进入复习 →</button>
        </div>
      </section>

      <!-- 收藏 -->
      <section v-show="mod === 'fav'">
        <div class="wb-head"><h1 class="wb-title">我的收藏</h1></div>
        <div class="trend-card">
          <div v-for="f in favList" :key="f.id" class="dash-row" @click="openDoc(f)">
            <span class="dr-name ellipsis">{{ f.title }}</span>
            <span class="ap-meta">{{ f.type }}</span>
          </div>
          <div v-if="!favList.length" class="ap-meta" style="padding:16px 0">还没有收藏</div>
          <button class="more-btn" type="button" @click="go('/zhiyu/user/favorites')">全部收藏 →</button>
        </div>
      </section>

      <!-- 其它模块直接跳路由，侧栏保持「中控台」感 -->
      <section v-if="mod === 'link'">
        <div class="wb-head"><h1 class="wb-title">{{ linkLabel }}</h1></div>
        <div class="trend-card"><p class="ap-meta">正在打开…</p></div>
      </section>
    </main>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onUnmounted, nextTick } from 'vue'
import { useRouter } from 'vue-router'
import * as echarts from 'echarts/core'
import { PieChart, LineChart } from 'echarts/charts'
import { GridComponent, TooltipComponent, LegendComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import api from '@/utils/api.js'
import { useAuthStore } from '@/stores/auth.js'

echarts.use([PieChart, LineChart, GridComponent, TooltipComponent, LegendComponent, CanvasRenderer])

const router = useRouter()
const auth = useAuthStore()

const mod = ref('dash')
const linkLabel = ref('')
const stats = ref({ due: 0, done_today: 0, streak: 0, reviewed_total: 0 })
const today = ref(null)
const readingList = ref([])
const heatmap = ref([])
const heatTotal = ref(0)
const reviewList = ref([])
const favList = ref([])
const myNotes = ref([])
const dailyQ = ref(null)
const topicPreview = ref([])

const readChartRef = ref(null)
const pieChartRef = ref(null)
let readChart = null
let pieChart = null

const menus = [
  { id: 'dash', icon: '📊', label: '总览' },
  { id: 'review', icon: '🔁', label: '复习' },
  { id: 'fav', icon: '⭐', label: '收藏' },
  { id: 'daily', icon: '❓', label: '每日一问', to: '/zhiyu/daily' },
  { id: 'topics', icon: '💬', label: '知屿话题', to: '/zhiyu/topics' },
  { id: 'admin', icon: '📚', label: '书房', to: '/zhiyu/admin' },
  { id: 'docs', icon: '🗂', label: '阅览室', to: '/zhiyu/docs' },
  { id: 'notes', icon: '🌐', label: '笔记广场', to: '/zhiyu/notes' },
  { id: 'activity', icon: '🕒', label: '修改记录', to: '/zhiyu/activity' },
  { id: 'mall', icon: '🪙', label: '商城', to: '/zhiyu/mall' },
]

const dateText = computed(() => {
  const d = new Date()
  const week = ['日', '一', '二', '三', '四', '五', '六'][d.getDay()]
  return `${d.getMonth() + 1} 月 ${d.getDate()} 日 · 周${week}`
})
const lastRead = computed(() => readingList.value[0] || null)
const favPreview = computed(() => favList.value.slice(0, 5))

function onMenu(m) {
  if (m.to) {
    linkLabel.value = m.label
    mod.value = 'link'
    router.push(m.to)
    return
  }
  mod.value = m.id
  if (m.id === 'dash') nextTick(initCharts)
}

const go = (p) => router.push(p)
const quickWrite = () => router.push('/zhiyu/edit')
function openDoc(doc) {
  const key = doc.public_id || doc.doc_id || doc.id
  if (key) router.push('/zhiyu/docs/' + key)
}

const heatLevel = (sec) => {
  if (sec <= 0) return 0
  if (sec < 600) return 1
  if (sec < 1800) return 2
  if (sec < 3600) return 3
  return 4
}
const heatColor = (lvl) => ['var(--btn-bg)', '#9be9a8', '#40c463', '#30a14e', '#216e39'][lvl]

function last7() {
  const map = {}
  heatmap.value.forEach((c) => { map[c.date] = c.seconds })
  const days = []
  const mins = []
  const now = new Date()
  for (let i = 6; i >= 0; i--) {
    const d = new Date(now)
    d.setDate(d.getDate() - i)
    const key = d.toISOString().slice(0, 10)
    days.push(`${d.getMonth() + 1}/${d.getDate()}`)
    mins.push(Math.round((map[key] || 0) / 60))
  }
  return { days, mins }
}

function initCharts() {
  if (readChartRef.value) {
    if (!readChart) readChart = echarts.init(readChartRef.value)
    const { days, mins } = last7()
    readChart.setOption({
      grid: { left: 36, right: 12, top: 24, bottom: 8 },
      tooltip: { trigger: 'axis' },
      xAxis: { type: 'category', data: days, axisLine: { lineStyle: { color: '#94a3b8' } }, axisLabel: { color: '#64748b' } },
      yAxis: { type: 'value', splitLine: { lineStyle: { color: 'rgba(148,163,184,.25)' } }, axisLabel: { color: '#64748b' } },
      series: [{
        type: 'line', smooth: true, data: mins, symbolSize: 6,
        lineStyle: { width: 2, color: '#3b82f6' },
        itemStyle: { color: '#3b82f6' },
        areaStyle: { color: 'rgba(59,130,246,.12)' },
      }],
    })
  }
  if (pieChartRef.value) {
    if (!pieChart) pieChart = echarts.init(pieChartRef.value)
    const byType = {}
    myNotes.value.forEach((n) => {
      const t = n.type || '未分类'
      byType[t] = (byType[t] || 0) + 1
    })
    const data = Object.keys(byType).map((k) => ({ name: k, value: byType[k] })).slice(0, 8)
    pieChart.setOption({
      tooltip: { trigger: 'item' },
      legend: { bottom: 0, textStyle: { color: '#64748b', fontSize: 11 } },
      series: [{
        type: 'pie', radius: ['36%', '62%'], center: ['50%', '44%'],
        data: data.length ? data : [{ name: '暂无', value: 1 }],
        label: { show: false },
        itemStyle: { borderColor: '#fff', borderWidth: 2 },
      }],
    })
  }
}

function onResize() {
  readChart?.resize()
  pieChart?.resize()
}

async function loadHeatmap() {
  try {
    const res = await api.get('/user/heatmap')
    const map = {}
    ;(res.data.data || []).forEach((d) => { map[d.date] = d.seconds })
    const cells = []
    const now = new Date()
    const start = new Date(now)
    start.setDate(start.getDate() - 90)
    start.setDate(start.getDate() - start.getDay())
    for (let d = new Date(start); d <= now; d.setDate(d.getDate() + 1)) {
      const key = d.toISOString().slice(0, 10)
      cells.push({ date: key, seconds: map[key] || 0 })
    }
    heatTotal.value = cells.reduce((s, c) => s + c.seconds, 0)
    heatmap.value = cells
  } catch (e) { /* 忽略 */ }
}

async function loadAll() {
  if (!auth.isLogin) return
  try { stats.value = (await api.get('/review/stats')).data || stats.value } catch (e) { /* 忽略 */ }
  try { today.value = (await api.get('/user/today')).data } catch (e) { /* 忽略 */ }
  try { readingList.value = (await api.get('/reading-list')).data?.list || [] } catch (e) { /* 忽略 */ }
  try {
    const r = await api.get('/review/due')
    reviewList.value = r.data?.list || []
  } catch (e) { reviewList.value = [] }
  try {
    const r = await api.get('/users/' + (auth.user?.id) + '/favorites')
    favList.value = r.data || []
  } catch (e) { favList.value = [] }
  try {
    const r = await api.get('/docs', { params: { scope: 'mine' } })
    myNotes.value = r.data || []
  } catch (e) { /* 忽略 */ }
  try {
    const r = await api.get('/daily/today')
    dailyQ.value = r.data?.question || null
  } catch (e) { dailyQ.value = null }
  try {
    const r = await api.get('/topics', { params: { size: 5 } })
    topicPreview.value = r.data?.items || []
  } catch (e) { topicPreview.value = [] }
  await loadHeatmap()
  await nextTick()
  initCharts()
}

onMounted(() => {
  loadAll()
  window.addEventListener('resize', onResize)
})
onUnmounted(() => {
  window.removeEventListener('resize', onResize)
  readChart?.dispose(); pieChart?.dispose()
})
</script>

<style scoped>
.wb-console {
  display: flex;
  min-height: calc(100vh - 60px);
  max-width: 1680px;
  margin: 0 auto;
  padding: 66px 24px 40px;
  gap: 20px;
}
.wb-side {
  width: 232px;
  flex-shrink: 0;
  position: fixed;
  left: max(0px, calc(50% - 840px));
  top: 60px;
  bottom: 0;
  overflow-y: auto;
  padding: 18px 14px;
  z-index: 50;
}
.wb-brand {
  font-weight: 700; font-size: 14px;
  padding: 6px 10px 14px; color: var(--text1);
  border-bottom: 1px solid var(--border); margin-bottom: 8px;
}
.wb-nav { display: flex; flex-direction: column; gap: 6px; }
.wb-nav-item {
  display: flex; align-items: center; gap: 10px;
  padding: 12px 14px; border: none; background: transparent;
  color: var(--text2); font-size: 14px; cursor: pointer;
  border-radius: 10px; text-align: left; line-height: 1.4;
}
.wb-nav-item:hover { background: color-mix(in srgb, var(--text2) 10%, transparent); color: var(--text1); }
.wb-nav-item.on {
  background: color-mix(in srgb, var(--brand-1) 16%, transparent);
  color: var(--brand-1); font-weight: 600;
}
.wb-foot { margin-top: 12px; padding-top: 10px; border-top: 1px solid var(--border); }
.wb-write-side {
  width: 100%; padding: 10px; border: none; border-radius: 10px;
  color: #fff; font-weight: 700; font-size: 13px; cursor: pointer;
  background: linear-gradient(120deg, var(--brand-1), var(--brand-2));
}
.wb-main { flex: 1; min-width: 0; margin-left: 240px; }
.wb-head { display: flex; align-items: flex-end; justify-content: space-between; margin: 4px 0 16px; }
.wb-date { margin: 0 0 4px; font-size: 12px; color: var(--text2); }
.wb-title { margin: 0; font-size: 22px; font-weight: 800; }

.stat-grid { display: grid; grid-template-columns: repeat(5, 1fr); gap: 14px; margin-bottom: 18px; }
.stat-card {
  padding: 18px 16px; border-radius: 14px;
  border: 1px solid var(--border); background: var(--btn-bg);
}
.stat-card.warn { cursor: pointer; }
.stat-card.warn b { color: #f59e0b; }
.sc-icon { font-size: 22px; margin-bottom: 8px; }
.stat-card b { display: block; font-size: 24px; color: var(--text1); margin-bottom: 4px; }
.stat-card span { font-size: 12.5px; color: var(--text2); }

.chart-pair { display: grid; grid-template-columns: 1.6fr 1fr; gap: 14px; margin-bottom: 14px; }
.trend-card {
  border-radius: 14px; border: 1px solid var(--border);
  background: var(--btn-bg); padding: 16px 16px 14px;
}
.trend-card h3 { margin: 0 0 12px; font-size: 14px; font-weight: 700; }
.echart-box { height: 240px; width: 100%; }
.heat-grid {
  display: grid; grid-template-columns: repeat(auto-fill, minmax(11px, 1fr)); gap: 3px;
}
.heat-cell { aspect-ratio: 1; border-radius: 3px; }
.heat-cell:hover { transform: scale(1.25); }
.heat-meta { margin-top: 10px; font-size: 12px; color: var(--text2); text-align: right; }
.quick-list { display: flex; flex-direction: column; gap: 6px; }
.quick-item {
  display: flex; align-items: center; gap: 8px;
  padding: 11px 14px; border-radius: 10px;
  border: 1px solid var(--border); background: transparent;
  color: var(--text1); font-size: 13.5px; cursor: pointer; text-align: left;
}
.quick-item:hover {
  background: color-mix(in srgb, var(--brand-1) 12%, transparent);
  border-color: color-mix(in srgb, var(--brand-1) 40%, transparent);
}
.dash-bottom { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; }
.dash-row {
  display: flex; align-items: center; justify-content: space-between; gap: 10px;
  padding: 10px 4px; border-bottom: 1px solid rgba(130,134,162,.12);
  cursor: pointer;
}
.dash-row:hover .dr-name { color: var(--brand-1); }
.dr-name { font-size: 13.5px; color: var(--text1); min-width: 0; }
.ellipsis { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.ap-meta { font-size: 12px; color: var(--text2); flex-shrink: 0; }
.more-btn {
  margin-top: 12px; padding: 9px 20px; border-radius: 999px; cursor: pointer;
  border: 1px solid color-mix(in srgb, var(--brand-1) 45%, transparent);
  background: color-mix(in srgb, var(--brand-1) 10%, transparent);
  color: var(--brand-1); font-size: 13px;
}

@media (max-width: 1100px) {
  .stat-grid { grid-template-columns: repeat(3, 1fr); }
  .chart-pair, .dash-bottom { grid-template-columns: 1fr; }
}
@media (max-width: 860px) {
  .wb-console { display: block; padding: 64px 12px 80px; }
  .wb-side {
    position: sticky; top: 52px; left: auto; bottom: auto;
    width: 100%; padding: 8px 0 10px;
    display: flex; flex-direction: column;
    background: color-mix(in srgb, var(--bg) 90%, transparent);
    backdrop-filter: blur(10px);
    z-index: 30;
  }
  .wb-brand, .wb-foot { display: none; }
  .wb-nav {
    flex-direction: row; overflow-x: auto; gap: 6px;
    scrollbar-width: none; padding-bottom: 2px;
  }
  .wb-nav::-webkit-scrollbar { display: none; }
  .wb-nav-item { flex: 0 0 auto; padding: 8px 12px; font-size: 13px; white-space: nowrap; }
  .wb-main { margin-left: 0; }
  .stat-grid { grid-template-columns: repeat(2, 1fr); gap: 8px; }
  .stat-card b { font-size: 18px; }
  .echart-box { height: 200px; }
}
</style>
