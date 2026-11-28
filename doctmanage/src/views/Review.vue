<!-- 复习队列（间隔重复）。算法见 docs/移动端与官网分层设计.md §3.3：
       忘了 → 重置 1 天；模糊 → 1/3/7；记住了 → 1/3/7/15/30 -->
<template>
  <div class="review-page">
    <div class="rv-head">
      <div>
        <h1 class="rv-title">今日复习</h1>
        <p class="rv-sub">
          <template v-if="total">还剩 {{ queue.length }} / {{ total }} 条</template>
          <template v-else-if="stats.reviewed_total">今天没有到期的了</template>
          <template v-else>队列还是空的</template>
        </p>
      </div>
      <div v-if="stats.streak > 0" class="rv-streak"><AppIcon name="flame" /> {{ stats.streak }} 天</div>
    </div>

    <!-- 进度 -->
    <div v-if="total" class="rv-bar">
      <div class="rv-bar-fill" :style="{ width: progress + '%' }"></div>
    </div>

    <!-- 卡片 -->
    <div v-if="current" class="rv-card">
      <div class="rv-card-top">
        <span class="rv-type">{{ current.type || '未分类' }}</span>
        <span class="rv-meta">
          第 {{ (current.reps || 0) + 1 }} 次
          <template v-if="current.last_reviewed_at"> · 上次 {{ current.last_reviewed_at }}</template>
        </span>
      </div>
      <h2 class="rv-name">{{ current.title }}</h2>
      <p v-if="current.excerpt" class="rv-excerpt">{{ current.excerpt }}</p>
      <div class="rv-tags">
        <span v-if="current.ann_count > 0"><AppIcon name="doc" /> {{ current.ann_count }} 条批注</span>
        <span>间隔 {{ current.interval_days }} 天</span>
      </div>

      <button class="rv-open" type="button" @click="openDoc">打开笔记看全文 →</button>

      <div class="rv-grades">
        <button class="rv-grade forgot" type="button" :disabled="busy" @click="grade('forgot')">
          <b><AppIcon name="frown" /> 忘了</b><i>明天再来</i>
        </button>
        <button class="rv-grade hard" type="button" :disabled="busy" @click="grade('hard')">
          <b><AppIcon name="meh" /> 模糊</b><i>3 天后</i>
        </button>
        <button class="rv-grade good" type="button" :disabled="busy" @click="grade('good')">
          <b><AppIcon name="smile" /> 记住了</b><i>拉长间隔</i>
        </button>
      </div>

      <button class="rv-skip" type="button" :disabled="busy" @click="skip">跳过这条</button>
    </div>

    <!-- 完成态 -->
    <div v-else-if="loaded" class="rv-done">
      <div class="rv-done-ico"><AppIcon name="sparkles" /></div>
      <h2>今日复习完成</h2>
      <p v-if="stats.done_today">今天共复习 {{ stats.done_today }} 条</p>
      <p v-else>还没有需要复习的笔记</p>
      <p class="rv-done-hint">去「发现」里看看别人的笔记，或从「我的」里把笔记加入复习</p>
      <div class="rv-done-acts">
        <button type="button" class="rv-btn primary" @click="$router.push('/zhiyu/notes')">去发现</button>
        <button type="button" class="rv-btn" @click="$router.push('/zhiyu/admin')">我的笔记</button>
      </div>
    </div>

    <div v-else class="rv-loading">加载中…</div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import api from '@/utils/api.js'
import AppIcon from '@/design/AppIcon.vue'

const router = useRouter()
const queue = ref([])
const total = ref(0)
const stats = ref({ due: 0, done_today: 0, streak: 0, reviewed_total: 0 })
const busy = ref(false)
const loaded = ref(false)

const current = computed(() => queue.value[0] || null)
const progress = computed(() => {
  if (!total.value) return 0
  return Math.round(((total.value - queue.value.length) / total.value) * 100)
})

async function load() {
  try {
    const r = await api.get('/review/due')
    queue.value = r.data.list || []
    total.value = r.data.total || 0
  } catch (e) {
    ElMessage.error('复习列表加载失败')
  }
  try {
    const s = await api.get('/review/stats')
    stats.value = s.data || stats.value
  } catch (e) { /* 忽略 */ }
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
    loadStats()
  } catch (e) {
    ElMessage.error(e?.response?.data?.error || '提交失败')
  } finally {
    busy.value = false
  }
}

async function loadStats() {
  try {
    const s = await api.get('/review/stats')
    stats.value = s.data || stats.value
  } catch (e) { /* 忽略 */ }
}

function skip() {
  if (queue.value.length <= 1) { ElMessage.info('这是最后一条了'); return }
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
  padding: 64px 14px 76px;
  max-width: 720px;
  margin: 0 auto;
}
.rv-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 12px;
}
.rv-title { margin: 0 0 4px; font-size: 20px; font-weight: 800; color: var(--text1); }
.rv-sub { margin: 0; font-size: 12px; color: var(--text2); }
.rv-streak {
  flex-shrink: 0;
  font-size: 12px;
  font-weight: 700;
  color: var(--text1);
  background: color-mix(in srgb, var(--brand-1, #3b82f6) 10%, transparent);
  border-radius: 999px;
  padding: 5px 11px;
  display: inline-flex; align-items: center; gap: 4px;
}
.rv-streak .app-ic { width: 13px; height: 13px; color: var(--brand-1); }

.rv-bar {
  height: 4px;
  border-radius: 999px;
  background: color-mix(in srgb, var(--border) 70%, transparent);
  overflow: hidden;
  margin-bottom: 16px;
}
.rv-bar-fill {
  height: 100%;
  border-radius: 999px;
  background: linear-gradient(90deg, var(--brand-1, #3b82f6), var(--brand-2, #6366f1));
  transition: width .3s ease;
}

.rv-card {
  border: 1px solid var(--border);
  border-radius: 18px;
  background: var(--bg-soft, #fff);
  padding: 16px 15px 14px;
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
  gap: 8px;
  margin-bottom: 9px;
}
.rv-type {
  font-size: 11px;
  font-weight: 700;
  color: var(--brand-1, #3b82f6);
  background: color-mix(in srgb, var(--brand-1, #3b82f6) 11%, transparent);
  border-radius: 999px;
  padding: 3px 9px;
}
.rv-meta { font-size: 11px; color: var(--text2); }
.rv-name { margin: 0 0 8px; font-size: 17px; font-weight: 800; color: var(--text1); line-height: 1.4; }
.rv-excerpt {
  margin: 0 0 10px;
  font-size: 13px;
  line-height: 1.7;
  color: var(--text2);
}
.rv-tags { display: flex; gap: 12px; font-size: 11.5px; color: var(--text2); margin-bottom: 12px; }

.rv-open {
  width: 100%;
  border: 1px solid var(--border);
  background: transparent;
  border-radius: 12px;
  padding: 10px;
  font-size: 12.5px;
  color: var(--text1);
  cursor: pointer;
  margin-bottom: 12px;
}
.rv-open:active { transform: scale(.99); }

.rv-grades { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; }
.rv-grade {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 3px;
  padding: 12px 4px;
  border-radius: 13px;
  border: 1px solid var(--border);
  background: var(--bg-1, #fff);
  cursor: pointer;
  transition: transform .14s ease, border-color .16s ease;
}
.rv-grade:active { transform: scale(.96); }
.rv-grade b { font-size: 13px; font-weight: 700; color: var(--text1); display: inline-flex; align-items: center; gap: 5px; }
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
  margin-top: 10px;
  border: none;
  background: transparent;
  color: var(--text2);
  font-size: 12px;
  cursor: pointer;
  padding: 6px;
}

.rv-done { text-align: center; padding: 44px 10px; }
.rv-done-ico { font-size: 40px; margin-bottom: 12px; display: inline-flex; color: var(--brand-1); }
.rv-done-ico .app-ic { width: 40px; height: 40px; }
.rv-done h2 { margin: 0 0 8px; font-size: 18px; font-weight: 800; color: var(--text1); }
.rv-done p { margin: 0 0 6px; font-size: 13px; color: var(--text2); }
.rv-done-hint { font-size: 11.5px !important; opacity: .8; margin-bottom: 20px !important; }
.rv-done-acts { display: flex; gap: 10px; justify-content: center; }
.rv-btn {
  border: 1px solid var(--border);
  background: var(--bg-soft, #fff);
  border-radius: 999px;
  padding: 9px 20px;
  font-size: 13px;
  color: var(--text1);
  cursor: pointer;
}
.rv-btn.primary {
  background: var(--brand-1, #3b82f6);
  border-color: var(--brand-1, #3b82f6);
  color: #fff;
  font-weight: 700;
}
.rv-loading { text-align: center; padding: 50px 0; color: var(--text2); font-size: 13px; }
</style>
