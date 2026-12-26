<!-- 帮助与反馈（2026-12-26 遗留组）：提交反馈 + 我的反馈（状态/回复可见）。
     网页此前只有官网联系页走邮件，应用内无反馈入口、交了也查不到。 -->
<template>
  <div class="hf-page">
    <div class="hf-head">
      <button class="hf-back" type="button" @click="$router.back()">←</button>
      <h1 class="hf-title">帮助与反馈</h1>
    </div>

    <section class="hf-sec">
      <h2>提交反馈</h2>
      <div class="hf-cats">
        <button v-for="c in cats" :key="c.key" type="button" class="hf-chip"
                :class="{ on: category === c.key }" @click="category = c.key">{{ c.label }}</button>
      </div>
      <textarea v-model="content" class="hf-input" rows="5" maxlength="2000"
                placeholder="把问题写清楚一点：你在哪个页面、点了什么、看到了什么"></textarea>
      <div class="hf-actions">
        <span class="hf-hint">{{ auth.isLogin ? '提交后能在下面「我的反馈」里看处理状态和回复' : '没登录也能提交；登录后提交才能在「我的反馈」里看回复' }}</span>
        <button class="hf-btn primary" type="button" :disabled="!canSubmit || submitting" @click="submit">
          {{ submitting ? '提交中…' : '提交反馈' }}
        </button>
      </div>
    </section>

    <section class="hf-sec">
      <h2>我的反馈</h2>
      <div v-if="!auth.isLogin" class="hf-tip">
        登录后能看到你提交过的反馈和回复。
        <button class="hf-btn" type="button" @click="$router.push({ path: '/login', query: { redirect: '/zhiyu/help-feedback' } })">去登录</button>
      </div>
      <div v-else-if="mineLoading" class="hf-tip">加载中…</div>
      <div v-else-if="mineError" class="hf-tip">
        我的反馈没加载出来，你交过的反馈还在。
        <button class="hf-btn" type="button" @click="loadMine">重新加载</button>
      </div>
      <div v-else-if="!mine.length" class="hf-tip">还没有提交过反馈，上面写一条试试。</div>
      <div v-for="f in mine" :key="f.id" class="hf-item">
        <div class="hf-item-head">
          <span class="hf-cat">{{ catLabel(f.category) }}</span>
          <span class="hf-status" :class="f.status">{{ statusLabel(f.status) }}</span>
          <span class="hf-date">{{ fmtDate(f.created_at) }}</span>
        </div>
        <p class="hf-content">{{ f.content }}</p>
        <p v-if="f.reply" class="hf-reply"><b>回复：</b>{{ f.reply }}</p>
        <p v-else-if="f.status === 'done'" class="hf-noreply">已处理，没有留下文字回复。</p>
      </div>
      <button v-if="hasMore" class="hf-btn hf-more" type="button" :disabled="loadingMore" @click="loadMore">
        {{ loadingMore ? '加载中…' : '查看更多' }}
      </button>
    </section>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import toast from '@/utils/toast.js'
import api from '@/utils/api.js'
import { useAuthStore } from '@/stores/auth.js'

const auth = useAuthStore()
const cats = [
  { key: 'bug', label: '出问题了' },
  { key: 'suggestion', label: '功能建议' },
  { key: 'account', label: '账号问题' },
  { key: 'other', label: '其他' },
]
const category = ref('bug')
const content = ref('')
const submitting = ref(false)
const canSubmit = computed(() => content.value.trim().length >= 2)

const mine = ref([])
const mineLoading = ref(false)
const mineError = ref(false)
const page = ref(1)
const hasMore = ref(false)
const loadingMore = ref(false)

function catLabel(k) { return (cats.find((c) => c.key === k) || {}).label || '其他' }
function statusLabel(s) {
  return { new: '待处理', read: '已看到', done: '已处理' }[s] || s
}
function fmtDate(s) { return s ? String(s).slice(0, 16) : '' }

async function submit() {
  if (!canSubmit.value || submitting.value) return
  submitting.value = true
  try {
    await api.post('/feedback', { category: category.value, content: content.value.trim() })
    content.value = ''
    toast.success('反馈已提交，谢谢你')
    if (auth.isLogin) loadMine()
  } catch (e) {
    toast.error(e?.response?.data?.error || '提交失败，写的内容还在，再点一次试试')
  }
  submitting.value = false
}

async function loadMine() {
  mineLoading.value = true
  mineError.value = false
  try {
    const r = await api.get('/feedback/mine', { params: { page: 1, limit: 20 } })
    mine.value = r.data?.items || []
    hasMore.value = !!r.data?.has_more
    page.value = 1
  } catch (e) {
    mineError.value = true
  }
  mineLoading.value = false
}
async function loadMore() {
  if (loadingMore.value || !hasMore.value) return
  loadingMore.value = true
  try {
    const r = await api.get('/feedback/mine', { params: { page: page.value + 1, limit: 20 } })
    const seen = new Set(mine.value.map((x) => x.id))
    mine.value = mine.value.concat((r.data?.items || []).filter((x) => !seen.has(x.id)))
    hasMore.value = !!r.data?.has_more
    page.value += 1
  } catch (e) {
    toast.error('更多反馈没加载出来，再点一次试试')
  }
  loadingMore.value = false
}
onMounted(() => { if (auth.isLogin) loadMine() })
</script>

<style scoped>
.hf-page { padding: var(--page-pad-top) 32px 76px; max-width: 760px; margin: 0 auto; box-sizing: border-box; }
.hf-head { display: flex; align-items: center; gap: 10px; margin-bottom: var(--sp-4); }
.hf-back { border: none; background: transparent; font-size: 18px; color: var(--text1); cursor: pointer; padding: 2px var(--sp-1); }
.hf-title { margin: 0; font-size: var(--title-sm); font-weight: 800; color: var(--text1); font-family: var(--font-display); }
.hf-sec { margin-bottom: var(--sp-5, 28px); }
.hf-sec h2 { font-family: var(--font-display); font-size: var(--fs-lg); color: var(--text1); margin: 0 0 var(--sp-3); }
.hf-cats { display: flex; gap: 8px; flex-wrap: wrap; margin-bottom: var(--sp-3); }
.hf-chip { border: 1px solid var(--border); background: transparent; color: var(--text1);
  border-radius: 999px; padding: 7px 16px; cursor: pointer; font-size: var(--fs-sm); font-family: inherit; }
.hf-chip.on { background: var(--brand-1); border-color: var(--brand-1); color: #fff; }
.hf-input { width: 100%; box-sizing: border-box; border: 1px solid var(--border); border-radius: 14px;
  background: transparent; color: var(--text1); padding: 12px 14px; font-size: var(--fs-base);
  font-family: inherit; line-height: 1.6; resize: vertical; }
.hf-actions { display: flex; align-items: center; gap: 12px; margin-top: var(--sp-3); flex-wrap: wrap; }
.hf-hint { flex: 1; min-width: 200px; font-size: var(--fs-xs); color: var(--text2); line-height: 1.6; }
.hf-btn { border: 1px solid var(--border); background: transparent; color: var(--text1);
  border-radius: 999px; padding: 9px 24px; cursor: pointer; font-size: var(--fs-sm); font-family: inherit; }
.hf-btn.primary { background: var(--brand-1); border-color: var(--brand-1); color: #fff; }
.hf-btn:disabled { opacity: .55; cursor: default; }
.hf-more { display: block; margin: 18px auto 0; }
.hf-tip { color: var(--text2); font-size: var(--fs-md); padding: 18px 0; display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
.hf-item { padding: 13px 4px; border-bottom: 1px solid var(--border); }
.hf-item-head { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.hf-cat { font-size: 10.5px; font-weight: 700; color: var(--brand-1);
  background: color-mix(in srgb, var(--brand-1) 11%, transparent); border-radius: 999px; padding: 3px 9px; }
.hf-status { font-size: var(--fs-xs); color: var(--text2); border: 1px solid var(--border);
  border-radius: 999px; padding: 2px 10px; }
.hf-status.done { color: var(--brand-1); border-color: color-mix(in srgb, var(--brand-1) 45%, transparent); }
.hf-date { margin-left: auto; font-size: var(--fs-xs); color: var(--text2); }
.hf-content { margin: 8px 0 0; color: var(--text1); font-size: var(--fs-base); line-height: 1.65; white-space: pre-wrap; word-break: break-word; }
.hf-reply { margin: 8px 0 0; padding: 10px 12px; border-radius: 12px; color: var(--text1);
  background: color-mix(in srgb, var(--brand-1) 8%, transparent); font-size: var(--fs-md); line-height: 1.65; white-space: pre-wrap; }
.hf-noreply { margin: 8px 0 0; font-size: var(--fs-sm); color: var(--text2); }
@media (max-width: 900px) { .hf-page { padding-left: var(--sp-3); padding-right: var(--sp-3); } }
</style>
