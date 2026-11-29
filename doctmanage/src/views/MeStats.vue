<!-- 学习统计（移动端「我的」下钻页）：阅读时长 + 90 天热力图 + 复习数据 -->
<template>
  <div class="st-page">
    <div class="st-head">
      <button class="st-back" type="button" @click="$router.back()">←</button>
      <h1 class="st-title">学习统计</h1>
    </div>

    <!-- 零数据引导：什么都没读过时不留一页空白 -->
    <div v-if="isEmpty" class="st-empty">
      <p class="st-empty-title">还没有学习记录</p>
      <p class="st-empty-sub">读一篇笔记，这里就开始有你的足迹了。</p>
      <button class="st-empty-go" type="button" @click="$router.push('/zhiyu/docs')">去读一篇笔记</button>
    </div>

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
    <section class="st-block">
      <h2 class="st-h2">阅读</h2>
      <div class="st-grid">
        <div class="st-cell">
          <b>{{ readMinutes }}</b><span>近 90 天分钟</span>
        </div>
        <div class="st-cell">
          <b>{{ activeDays }}</b><span>有阅读的天数</span>
        </div>
      </div>

      <div class="st-heat">
        <div v-for="(d, i) in heat" :key="i" class="st-dot" :class="'lv' + d.level"
             :title="d.date + ' · ' + d.minutes + ' 分钟'" />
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

const stats = ref({ due: 0, done_today: 0, streak: 0, reviewed_total: 0 })
const raw = ref([])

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

onMounted(async () => {
  try {
    const r = await api.get('/review/stats')
    stats.value = r.data || stats.value
  } catch (e) { /* 忽略 */ }
  try {
    const h = await api.get('/user/heatmap')
    raw.value = h.data?.data || []
  } catch (e) { /* 忽略 */ }
})
</script>

<style scoped>
.st-page { padding: 64px 14px 76px; max-width: 720px; margin: 0 auto; }
.st-head { display: flex; align-items: center; gap: 10px; margin-bottom: 16px; }
.st-back { border: none; background: transparent; font-size: 18px; color: var(--text1); cursor: pointer; padding: 2px 4px; }
.st-title { margin: 0; font-size: 19px; font-weight: 800; color: var(--text1); }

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
.st-cell b { font-size: 19px; font-weight: 800; color: var(--text1); }
.st-cell span { font-size: 10.5px; color: var(--text2); text-align: center; }
/* 阅读那一组是两列 */
.st-block:nth-of-type(2) .st-grid { grid-template-columns: repeat(2, 1fr); }

.st-heat {
  display: grid;
  grid-template-columns: repeat(15, 1fr);
  gap: 4px;
  margin-top: 14px;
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

.st-empty {
  text-align: center;
  padding: 26px 16px 22px;
  margin-bottom: 20px;
  border: 1px solid var(--border);
  border-radius: 16px;
  background: var(--bg-soft, #fff);
}
.st-empty-title { margin: 0 0 6px; font-family: var(--font-display); font-size: 16px; font-weight: 700; color: var(--text1); }
.st-empty-sub { margin: 0 0 14px; font-size: 12.5px; color: var(--text2); }
.st-empty-go {
  border: none;
  border-radius: 999px;
  padding: 9px 18px;
  background: var(--brand-1);
  color: #fff;
  font-size: 13px;
  font-weight: 700;
  cursor: pointer;
}
.st-empty-go:active { transform: scale(.97); }
</style>
