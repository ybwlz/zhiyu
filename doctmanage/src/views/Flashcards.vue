<!-- 闪卡（网页补页，与 App 同接口）：今日到期翻卡打分、全部卡片按分组看、新建卡。
     加载失败明说可重试不装空；打分/删除失败留原地不假成功。 -->
<template>
  <div class="box-page">
    <div class="box-head">
      <button class="box-back" type="button" @click="$router.back()" aria-label="返回">←</button>
      <h1 class="box-title">闪卡</h1>
      <span class="box-count">到期翻卡自评，间隔自动拉长</span>
    </div>
    <div class="seg">
      <button type="button" :class="{ on: tab === 'due' }" @click="switchTab('due')">今日复习</button>
      <button type="button" :class="{ on: tab === 'all' }" @click="switchTab('all')">全部卡片</button>
      <button type="button" :class="{ on: tab === 'new' }" @click="switchTab('new')">新建</button>
    </div>

    <div v-if="loading" class="box-tip">加载中…</div>
    <div v-else-if="loadError" class="done">
      <p>{{ loadError }}，没加载出来，不代表没有卡片。</p>
      <button type="button" class="pill primary" @click="reload">重试</button>
    </div>

    <template v-else-if="tab === 'due'">
      <EmptyState v-if="!due.length" icon="sparkles" title="今天没有到期的闪卡"
        :text="dueTotal ? '这一轮都复习完了' : '还没有闪卡，建一张今天就能复习'"
        cta-text="新建闪卡" secondary-cta-text="看全部卡片"
        @cta="switchTab('new')" @cta-secondary="switchTab('all')" />
      <template v-else>
        <p class="meta">还剩 {{ due.length }} 张<span v-if="dueTotal > due.length">（今天共到期 {{ dueTotal }} 张，先复习这些）</span></p>
        <div class="card" :class="{ flipped }" role="button" tabindex="0"
          :aria-label="flipped ? '答案面，点卡翻回问题' : '问题面，点卡看答案'"
          @click="flipCard" @keydown.enter="flipCard" @keydown.space.prevent="flipCard">
          <span class="tag">{{ cur.deck || '未分组' }} · {{ flipped ? '答案面' : '问题面' }}</span>
          <div class="flip-inner">
            <p v-if="!flipped" class="front">{{ cur.front }}</p>
            <p v-else class="back">{{ cur.back }}</p>
          </div>
          <p class="flip-hint">{{ flipped ? '点卡翻回问题' : '想好了点卡翻面看答案' }}</p>
          <button v-if="!flipped" type="button" class="pill primary" @click.stop="flipped = true">看答案</button>
          <div v-else class="row-acts" @click.stop>
            <button type="button" class="pill" :disabled="busy" @click="grade('forgot')">忘了 · 明天再来</button>
            <button type="button" class="pill" :disabled="busy" @click="grade('hard')">模糊 · {{ cur.next_hard_days || 3 }} 天后</button>
            <button type="button" class="pill primary" :disabled="busy" @click="grade('good')">记住了 · 拉长间隔</button>
          </div>
        </div>
      </template>
    </template>

    <template v-else-if="tab === 'all'">
      <div class="search-row">
        <input v-model="cardQuery" class="search-input" aria-label="搜闪卡的问题、答案或分组" placeholder="搜问题、答案或分组" @keyup.enter="searchCards" />
        <button type="button" class="pill" @click="searchCards">搜索</button>
        <button v-if="cardQuery" type="button" class="pill" @click="cardQuery = ''; searchCards()">清除</button>
      </div>
      <div v-if="decks.length" class="chips">
        <button type="button" class="chip" :class="{ on: deckFilter === null }" @click="pickDeck(null)">全部</button>
        <button v-for="d in decks" :key="d.deck" type="button" class="chip" :class="{ on: deckFilter === d.deck }"
          @click="pickDeck(d.deck)">{{ d.deck || '未分组' }} {{ d.total }}<span v-if="d.due"> · 到期 {{ d.due }}</span></button>
      </div>
      <EmptyState v-if="!cards.length" icon="doc" :title="cardQuery.trim() ? '没搜到这样的卡' : '这里还没有闪卡'"
        :text="cardQuery.trim() ? '换个词，或清除搜索看全部' : '新建一张，或在笔记里让 AI 抽卡确认入库'" cta-text="新建闪卡" @cta="switchTab('new')" />
      <div v-for="c in cards" :key="c.id" class="row">
        <div class="row-main">
          <span>{{ c.front }}</span>
          <span class="meta">{{ c.deck || '未分组' }} · 已复习 {{ c.reps || 0 }} 次</span>
        </div>
        <button type="button" class="pill small" @click="openEdit(c)">编辑</button>
        <button type="button" class="pill small" :disabled="busyId === c.id" @click="del(c)">删除</button>
      </div>
      <p v-if="moreError" class="err">{{ moreError }} <button type="button" class="pill small" @click="loadMore">重试</button></p>
      <button v-else-if="hasMore" type="button" class="pill more" :disabled="loadingMore" @click="loadMore">
        {{ loadingMore ? '加载中…' : '加载更多' }}</button>
    </template>

    <template v-else-if="tab === 'edit' && editing">
      <div class="form-col">
        <p class="meta">改这张卡的内容，复习进度不会丢（已复习 {{ editing.reps || 0 }} 次照旧）。</p>
        <label>问题面<textarea v-model="editForm.front" rows="3" aria-label="问题面" /></label>
        <label>答案面<textarea v-model="editForm.back" rows="4" aria-label="答案面" /></label>
        <label>分组（可空）<input v-model="editForm.deck" maxlength="60" aria-label="分组" /></label>
        <p v-if="!editForm.front.trim() || !editForm.back.trim()" class="hint">问题和答案都填了才能保存</p>
        <div class="row-acts">
          <button type="button" class="pill primary" :disabled="busy || !editForm.front.trim() || !editForm.back.trim()" @click="saveEdit">
            {{ busy ? '保存中…' : '保存修改' }}</button>
          <button type="button" class="pill" :disabled="busy" @click="switchTab('all')">不改了，回去</button>
        </div>
      </div>
    </template>

    <template v-else>
      <div class="form-col">
        <label>问题面<textarea v-model="form.front" rows="3" aria-label="只问一个点，如：光合作用的场所是？" placeholder="只问一个点，如：光合作用的场所是？" /></label>
        <label>答案面<textarea v-model="form.back" rows="4" aria-label="完整但精炼的答案" placeholder="完整但精炼的答案" /></label>
        <label>分组（可空）<input v-model="form.deck" maxlength="60" aria-label="如 生物" placeholder="如 生物" /></label>
        <p v-if="!form.front.trim() || !form.back.trim()" class="hint">问题和答案都填了才能建卡</p>
        <button type="button" class="pill primary submit" :disabled="busy || !form.front.trim() || !form.back.trim()" @click="create">
          {{ busy ? '建卡中…' : '建好这张卡' }}</button>
      </div>
    </template>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { confirmDialog } from '@/utils/confirm.js'
import toast from '@/utils/toast.js'
import api from '@/utils/api.js'
import EmptyState from '@/components/EmptyState.vue'

const tab = ref('due')
const loading = ref(true)
const loadError = ref('')
const due = ref([])
const dueTotal = ref(0)
const flipped = ref(false)
const busy = ref(false)
const decks = ref([])
const cards = ref([])
const deckFilter = ref(null)
const cardQuery = ref('')
const page = ref(1)
const hasMore = ref(false)
const loadingMore = ref(false)
const moreError = ref('')
const busyId = ref(null)
const form = ref({ front: '', back: '', deck: '' })
const editing = ref(null)
const editForm = ref({ front: '', back: '', deck: '' })
const cur = computed(() => due.value[0] || {})
function flipCard() { if (!busy.value) flipped.value = !flipped.value }
const errMsg = (e, d) => e?.response?.data?.error?.message || e?.response?.data?.error || d

async function loadDue() {
  loading.value = true; loadError.value = ''
  try {
    const r = await api.get('/flashcards/due')
    due.value = r.data.data?.items || []
    dueTotal.value = r.data.data?.total || 0
    flipped.value = false
  } catch (e) { loadError.value = errMsg(e, '今日闪卡加载失败') }
  loading.value = false
}
async function loadAll(more = false) {
  if (!more) { loading.value = true; loadError.value = '' }
  try {
    const params = { page: more ? page.value + 1 : 1, limit: 20 }
    if (deckFilter.value !== null) params.deck = deckFilter.value
    if (cardQuery.value.trim()) params.q = cardQuery.value.trim()
    const [r, d] = await Promise.all([
      api.get('/flashcards', { params }),
      more ? Promise.resolve(null) : api.get('/flashcards/decks'),
    ])
    const got = r.data.data?.items || []
    cards.value = more ? [...cards.value, ...got] : got
    if (more) page.value += 1; else page.value = 1
    hasMore.value = !!r.data.data?.has_more
    if (d) decks.value = d.data.data?.items || []
    moreError.value = ''
  } catch (e) {
    if (more) moreError.value = errMsg(e, '更多卡片没加载出来，已看到的还在')
    else loadError.value = errMsg(e, '闪卡加载失败')
  }
  loading.value = false; loadingMore.value = false
}
function loadMore() { if (loadingMore.value) return; loadingMore.value = true; loadAll(true) }
function pickDeck(d) { deckFilter.value = d; loadAll() }
function searchCards() { loadAll() }
function switchTab(t) {
  tab.value = t
  if (t === 'due') loadDue()
  else if (t === 'all') loadAll()
  else { loading.value = false; loadError.value = '' }
}
function reload() { tab.value === 'all' ? loadAll() : loadDue() }
function openEdit(c) {
  editing.value = c
  editForm.value = { front: c.front || '', back: c.back || '', deck: c.deck || '' }
  tab.value = 'edit'; loading.value = false; loadError.value = ''
}
async function saveEdit() {
  if (busy.value || !editing.value) return
  busy.value = true
  try {
    await api.patch(`/flashcards/${editing.value.id}`, {
      front: editForm.value.front.trim(), back: editForm.value.back.trim(),
      deck: editForm.value.deck.trim(),
    })
    toast.success('改好了，复习进度照旧')
    editing.value = null
    switchTab('all')
  } catch (e) { toast.error(errMsg(e, '没保存上，改动还在这一页，改好再点一次')) }
  busy.value = false
}
async function grade(g) {
  if (busy.value || !cur.value.id) return
  busy.value = true
  try {
    await api.post(`/flashcards/${cur.value.id}/grade`, { grade: g })
    due.value.shift(); flipped.value = false
    if (!due.value.length && dueTotal.value > 0) loadDue()
  } catch (e) { toast.error(errMsg(e, '打分没保存，这张卡还在，点一次重试')) }
  busy.value = false
}
async function del(c) {
  try {
    await confirmDialog('删除这张闪卡？删了找不回来。', '确认删除',
      { confirmButtonText: '删除', cancelButtonText: '再想想', type: 'warning' })
  } catch { return }
  busyId.value = c.id
  try {
    await api.delete(`/flashcards/${c.id}`)
    cards.value = cards.value.filter(x => x.id !== c.id)
    toast.success('这张卡删掉了')
  } catch (e) { toast.error(errMsg(e, '删除失败，卡片还在')) }
  busyId.value = null
}
async function create() {
  if (busy.value) return
  busy.value = true
  try {
    await api.post('/flashcards', {
      front: form.value.front.trim(), back: form.value.back.trim(),
      deck: form.value.deck.trim() || undefined,
    })
    form.value = { front: '', back: '', deck: '' }
    toast.success('建好了，今天就能复习')
    switchTab('due')
  } catch (e) { toast.error(errMsg(e, '建卡失败，填的内容还在，改好重试')) }
  busy.value = false
}
onMounted(loadDue)
</script>

<style scoped>
.box-page { padding: var(--page-pad-top) 32px 76px; max-width: 860px; margin: 0 auto; box-sizing: border-box; }
.box-head { display: flex; align-items: center; gap: 10px; margin-bottom: var(--sp-4); }
.box-back { border: none; background: transparent; font-size: 18px; color: var(--text1); cursor: pointer; padding: 2px var(--sp-1); min-height: 44px; }
.box-title { margin: 0; font-size: var(--title-sm); font-weight: var(--fw-xbold); color: var(--text1); flex: 1; font-family: var(--font-display); }
.box-count { font-size: var(--fs-sm); color: var(--text2); }
.box-tip { text-align: center; padding: 44px 0; color: var(--text2); }
.seg { display: inline-flex; border: 1px solid var(--border); border-radius: 999px; padding: 3px; margin-bottom: var(--sp-4); flex-wrap: wrap; }
.seg button { border: none; background: transparent; color: var(--text2); border-radius: 999px; padding: 6px 18px; min-height: 40px; cursor: pointer; font-size: var(--fs-sm); font-family: inherit; }
.seg button.on { background: var(--brand-1); color: #fff; }
.meta { font-size: var(--fs-sm); color: var(--text2); }
.card { border: 1px solid var(--border); border-radius: 16px; padding: 20px; color: var(--text1); cursor: pointer; perspective: 900px; }
.card:focus-visible { outline: 2px solid var(--brand-1); outline-offset: 2px; }
.flip-inner { animation: flipIn .32s ease; transform-origin: center; }
@keyframes flipIn { from { transform: rotateY(72deg); opacity: .25; } to { transform: rotateY(0); opacity: 1; } }
@media (prefers-reduced-motion: reduce) { .flip-inner { animation: none; } }
.flip-hint { font-size: var(--fs-xs); color: var(--text2); margin: 4px 0 12px; }
.tag { font-size: var(--fs-xs); color: var(--text2); border: 1px solid var(--border); border-radius: 999px; padding: 1px 9px; }
.front { font-size: var(--fs-lg); line-height: 1.8; white-space: pre-wrap; }
.back { line-height: 1.8; white-space: pre-wrap; border-top: 1px solid var(--border); padding-top: 12px; }
.pill { border: 1px solid var(--border); background: transparent; color: var(--text1); border-radius: 999px; padding: 7px 18px; min-height: 40px; cursor: pointer; font-size: var(--fs-sm); font-family: inherit; }
.pill.primary { background: var(--brand-1); border-color: var(--brand-1); color: #fff; }
.pill.small { padding: 3px 12px; min-height: 36px; flex-shrink: 0; }
.pill.more { margin-top: 16px; }
.pill:disabled { opacity: .55; cursor: default; }
.row-acts { display: flex; gap: 8px; flex-wrap: wrap; }
.search-row { display: flex; gap: 8px; flex-wrap: wrap; margin-bottom: 12px; }
.search-input { flex: 1; min-width: 180px; box-sizing: border-box; border: 1px solid var(--border); background: transparent; color: var(--text1); border-radius: 999px; padding: 8px 16px; min-height: 40px; font-size: var(--fs-sm); font-family: inherit; }
.chips { display: flex; gap: 8px; flex-wrap: wrap; margin-bottom: 12px; }
.chip { border: 1px solid var(--border); background: transparent; color: var(--text2); border-radius: 999px; padding: 5px 14px; min-height: 36px; cursor: pointer; font-family: inherit; font-size: var(--fs-sm); }
.chip.on { background: var(--brand-1); border-color: var(--brand-1); color: #fff; }
.row { display: flex; align-items: center; gap: 12px; padding: 11px var(--sp-1); border-bottom: 1px solid var(--border); color: var(--text1); }
.row-main { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 3px; overflow-wrap: anywhere; }
.err { color: var(--text2); font-size: var(--fs-sm); }
.done { text-align: center; padding: 36px 0; color: var(--text1); }
.form-col { display: flex; flex-direction: column; gap: 14px; max-width: 560px; color: var(--text1); }
.form-col label { display: flex; flex-direction: column; gap: 6px; font-size: var(--fs-sm); }
.form-col textarea, .form-col input { border: 1px solid var(--border); background: transparent; color: var(--text1); border-radius: 12px; padding: 10px 14px; font-size: var(--fs-base); font-family: inherit; }
.hint { color: var(--text2); font-size: var(--fs-sm); margin: 0; }
.submit { align-self: flex-start; }
@media (max-width: 900px) { .box-page { padding-left: var(--sp-3); padding-right: var(--sp-3); } .box-count { display: none; } }

/* 桌面宽屏放宽一档（2026-12-29）：860 在 1920 只占半屏 */
@media (min-width: 1440px) { .box-page { max-width: 1060px; } }
@media (min-width: 1760px) { .box-page { max-width: 1240px; } }
</style>
