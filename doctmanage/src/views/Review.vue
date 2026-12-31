<!-- 复习队列（间隔重复）。算法见 docs/移动端与官网分层设计.md §3.3：
       忘了 → 重置 1 天；模糊 → 1/3/7；记住了 → 1/3/7/15/30 -->
<template>
  <div class="review-page">
    <div class="rv-head">
      <div>
        <h1 class="rv-title">{{ $t('今日复习') }}</h1>
        <p class="rv-sub">
          <template v-if="total">{{ $t('还剩 {a} / {b} 条', { a: queue.length, b: total }) }}</template>
          <template v-else-if="!statsKnown">{{ $t('复习情况没加载出来') }}</template>
          <template v-else-if="stats.reviewed_total">{{ $t('今天没有到期的了') }}</template>
          <template v-else>{{ $t('队列还是空的') }}</template>
        </p>
      </div>
      <div v-if="stats.streak > 0" class="rv-streak"><AppIcon name="flame" /> {{ $t('{a} 天', { a: stats.streak }) }}</div>
    </div>

    <!-- 进度 -->
    <div v-if="total" class="rv-bar">
      <div class="rv-bar-fill" :style="{ width: progress + '%' }"></div>
    </div>

    <!-- 卡片 -->
    <div v-if="current" class="rv-card">
      <div class="rv-card-top">
        <span class="rv-type">{{current.type || $t('未分类')}}</span>
        <span class="rv-meta"> {{ $t('第 {a} 次', { a: (current.reps || 0) + 1 }) }} <template v-if="current.last_reviewed_at"> {{ $t('· 上次 {a}', { a: current.last_reviewed_at }) }}</template>
        </span>
      </div>
      <h2 class="rv-name">{{ current.title }}</h2>
      <p v-if="current.excerpt" class="rv-excerpt">{{ current.excerpt }}</p>
      <div class="rv-tags">
        <span v-if="current.ann_count > 0"><AppIcon name="doc" /> {{ $t('{a} 条批注', { a: current.ann_count }) }}</span>
        <span>{{ $t('间隔 {a} 天', { a: current.interval_days }) }}</span>
      </div>

      <button class="rv-open" type="button" @click="openDoc">{{ $t('打开笔记看全文 →') }}</button>

      <div class="rv-grades">
        <button class="rv-grade forgot" type="button" :disabled="busy" @click="grade('forgot')">
          <b><AppIcon name="frown" /> {{ $t('忘了') }}</b><i>{{ $t('明天再来') }}</i>
        </button>
        <button class="rv-grade hard" type="button" :disabled="busy" @click="grade('hard')">
          <b><AppIcon name="meh" /> {{ $t('模糊') }}</b><i>{{ hardLabel }}</i>
        </button>
        <button class="rv-grade good" type="button" :disabled="busy" @click="grade('good')">
          <b><AppIcon name="smile" /> {{ $t('记住了') }}</b><i>{{ $t('拉长间隔') }}</i>
        </button>
      </div>

      <button class="rv-skip" type="button" :disabled="busy" @click="skip">{{ $t('跳过这条') }}</button>
    </div>

    <div v-else-if="loadError" class="rv-loading">
      <p>{{ $t('{a}，没加载出来，不代表今天复习完了。', { a: loadError }) }}</p>
      <button class="rv-open" type="button" style="max-width:220px" @click="load">{{ $t('重试') }}</button>
    </div>
    <!-- 完成态 -->
    <EmptyState v-else-if="loaded" icon="sparkles" :title="$t('今日复习完成')"
      :text="!statsKnown ? $t('复习情况没加载出来') : stats.done_today ? $t('今天共复习 {a} 条', { a: stats.done_today }) : $t('还没有需要复习的笔记')"
      :hint="$t('去「发现」里看看别人的笔记，或从「我的」里把笔记加入复习')"
      :cta-text="$t('去发现')" :secondary-cta-text="$t('我的笔记')"
      @cta="$router.push('/zhiyu/notes')" @cta-secondary="$router.push('/zhiyu/admin')" />

    <div v-else class="rv-loading">{{ $t('加载中…') }}</div>
    <p v-if="loaded && !statsKnown && !current" class="rv-loading">
      {{ $t('复习情况没加载出来，今天复习了多少还不知道。') }}
      <button class="rv-open" type="button" style="max-width:220px" @click="loadStats">{{ $t('重试加载统计') }}</button>
    </p>
  </div>
</template>

<script setup>
import { t as tr } from '@/i18n/index.js'
import { ref, computed, onMounted } from 'vue'
import toast from '@/utils/toast.js'
import { useRouter } from 'vue-router'

import api from '@/utils/api.js'
import AppIcon from '@/design/AppIcon.vue'
import EmptyState from '@/components/EmptyState.vue'

const router = useRouter()
const queue = ref([])
const total = ref(0)
const stats = ref({ due: 0, done_today: 0, streak: 0, reviewed_total: 0 })
const busy = ref(false)
const loaded = ref(false)
const loadError = ref('')
const statsKnown = ref(false)

const current = computed(() => queue.value[0] || null)
// “模糊”按钮的下次间隔：读后端 /api/review/due 返回的 next_hard_days
//（与后端 grade 的 hard 分支同一公式），不再写死“3 天后”（P1'-2）
const hardLabel = computed(() => {
  const d = current.value?.next_hard_days
  return d ? tr('{a} 天后', { a: d }) : tr('3 天后')
})
const progress = computed(() => {
  if (!total.value) return 0
  return Math.round(((total.value - queue.value.length) / total.value) * 100)
})

async function load() {
  loadError.value = ''
  try {
    const r = await api.get('/review/due')
    queue.value = r.data.list || []
    total.value = r.data.total || 0
  } catch (e) {
    loadError.value = e?.response?.data?.error || tr('复习列表加载失败')
  }
  await loadStats()
  loaded.value = true
}

async function grade(g) {
  if (!current.value || busy.value) return
  busy.value = true
  try {
    await api.post(`/review/${current.value.doc_id}/grade`, { grade: g })
    queue.value.shift()
    // 让底栏角标跟着减
    window.dispatchEvent(new CustomEvent('zhiyu:review-changed'))
    await loadStats() // 最后一张打完等统计回来，完成态不报旧数
  } catch (e) {
    toast.error(e?.response?.data?.error || tr('提交失败'))
  } finally {
    busy.value = false
  }
}

async function loadStats() {
  try {
    const s = await api.get('/review/stats')
    stats.value = s.data || stats.value
    statsKnown.value = true
  } catch (e) { statsKnown.value = false }
}

function skip() {
  if (queue.value.length <= 1) { toast.info(tr('这是最后一条了')); return }
  queue.value.push(queue.value.shift())
}

function openDoc() {
  if (!current.value) return
  router.push('/zhiyu/notes/' + (current.value.public_id || current.value.doc_id))
}

onMounted(load)
</script>

<style scoped>
.review-page {
  padding: var(--page-pad-top) 14px 40px;
  max-width: var(--content-narrow);
  margin: 0 auto;
}
.rv-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 10px;
}
.rv-title { margin: 0 0 2px; font-size: 17px; font-weight: var(--fw-xbold); color: var(--text1); }
.rv-sub { margin: 0; font-size: var(--fs-sm); color: var(--text2); }
.rv-streak {
  flex-shrink: 0;
  font-size: var(--fs-sm);
  font-weight: var(--fw-bold);
  color: var(--text1);
  background: color-mix(in srgb, var(--brand-1, #3b82f6) 10%, transparent);
  border-radius: 999px;
  padding: 5px 11px;
  display: inline-flex; align-items: center; gap: var(--sp-1);
}
.rv-streak .app-ic { width: 13px; height: 13px; color: var(--brand-1); }

.rv-bar {
  height: 4px;
  border-radius: 999px;
  background: color-mix(in srgb, var(--border) 70%, transparent);
  overflow: hidden;
  margin-bottom: 10px;
}
.rv-bar-fill {
  height: 100%;
  border-radius: 999px;
  background: linear-gradient(90deg, var(--brand-1, #9a6a35), var(--brand-2, #c08a4e));
  transition: width .3s ease;
}

.rv-card {
  border: 1px solid var(--border);
  border-radius: 18px;
  background: var(--bg-soft, #fff);
  padding: 14px 14px 12px;
  box-shadow: var(--shadow-1, 0 8px 26px rgba(0,0,0,.08));
  animation: rvIn .22s ease;
}
@keyframes rvIn {
  from { opacity: 0; transform: translateY(8px) scale(.99); }
  to { opacity: 1; transform: none; }
}
.rv-card-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--sp-2);
  margin-bottom: 9px;
}
.rv-type {
  font-size: var(--fs-xs);
  font-weight: var(--fw-bold);
  color: var(--brand-1, #3b82f6);
  background: color-mix(in srgb, var(--brand-1, #3b82f6) 11%, transparent);
  border-radius: 999px;
  padding: 3px 9px;
}
.rv-meta { font-size: var(--fs-xs); color: var(--text2); }
.rv-name { margin: 0 0 6px; font-size: 16px; font-weight: var(--fw-xbold); color: var(--text1); line-height: 1.4; }
.rv-excerpt {
  margin: 0 0 10px;
  font-size: var(--fs-md);
  line-height: 1.6;
  color: var(--text2);
}
.rv-tags { display: flex; gap: var(--sp-3); font-size: 11.5px; color: var(--text2); margin-bottom: var(--sp-3); }

.rv-open {
  width: 100%;
  border: 1px solid var(--border);
  background: transparent;
  border-radius: var(--r-md);
  padding: 9px 10px;
  min-height: 40px;
  font-size: 12.5px;
  color: var(--text1);
  cursor: pointer;
  margin-bottom: 10px;
}
.rv-open:active { transform: scale(.99); }

.rv-grades { display: grid; grid-template-columns: repeat(3, 1fr); gap: var(--sp-2); }
.rv-grade {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 3px;
  padding: 10px var(--sp-1); min-height: 40px;
  border-radius: 13px;
  border: 1px solid var(--border);
  background: var(--bg-1, #fff);
  cursor: pointer;
  transition: transform .14s ease, border-color .16s ease;
}
.rv-grade:active { transform: scale(.96); }
.rv-grade b { font-size: var(--fs-md); font-weight: var(--fw-bold); color: var(--text1); display: inline-flex; align-items: center; gap: 5px; }
.rv-grade b .app-ic { width: 15px; height: 15px; }
.rv-grade.forgot b .app-ic { color: #e5484d; }
.rv-grade.hard b .app-ic { color: #f59e0b; }
.rv-grade.good b .app-ic { color: #10b981; }
.rv-grade i { font-size: 10.5px; font-style: normal; color: var(--text2); }
.rv-grade.forgot { border-color: color-mix(in srgb, #e5484d 40%, var(--border)); }
.rv-grade.hard { border-color: color-mix(in srgb, #f59e0b 40%, var(--border)); }
.rv-grade.good { border-color: color-mix(in srgb, #10b981 40%, var(--border)); }
.rv-grade:disabled { opacity: .55; }

.rv-skip {
  width: 100%;
  margin-top: 6px;
  min-height: 40px;
  border: none;
  background: transparent;
  color: var(--text2);
  font-size: var(--fs-sm);
  cursor: pointer;
  padding: 6px;
}

.rv-loading { text-align: center; padding: 24px 0; color: var(--text2); font-size: var(--fs-md); }

/* ── P1-2：基础断点 ── */
@media (max-width: 900px) {
  .review-page { padding-left: var(--sp-3); padding-right: var(--sp-3); }
}
@media (max-width: 480px) {
  .rv-card { padding: 14px var(--sp-3); }
  .rv-grades { gap: 6px; }
  .rv-grade { padding: 10px 2px; }
  .rv-grade b { font-size: var(--fs-sm); }
}
/* 触屏：跳过按钮点按区垫到 44px（评分按钮本身已高于 44px） */
@media (hover: none) and (pointer: coarse) {
  .rv-skip { min-height: 44px; }
}
</style>
