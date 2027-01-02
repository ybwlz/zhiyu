<!-- 闪卡（网页补页，与 App 同接口）：今日到期翻卡打分、全部卡片按分组看、新建卡。
     加载失败明说可重试不装空；打分/删除失败留原地不假成功。 -->
<template>
  <div class="box-page">
    <div class="box-head">
      <button class="box-back" type="button" @click="$router.back()" :aria-label="$t('返回')">←</button>
      <h1 class="box-title">{{ $t('闪卡') }}</h1>
      <span class="box-count">{{ $t('到期翻卡自评，间隔自动拉长') }}</span>
    </div>
    <div class="seg">
      <button type="button" :class="{ on: tab === 'due' }" @click="switchTab('due')">{{ $t('今日复习') }}</button>
      <button type="button" :class="{ on: tab === 'all' }" @click="switchTab('all')">{{ $t('全部卡片') }}</button>
      <button type="button" :class="{ on: tab === 'new' }" @click="switchTab('new')">{{ $t('新建') }}</button>
      <button type="button" :class="{ on: tab === 'gen' }" @click="switchTab('gen')">{{ $t('AI 生成') }}</button>
    </div>

    <div v-if="loading" class="box-tip">{{ $t('加载中…') }}</div>
    <div v-else-if="loadError" class="done">
      <p>{{ $t('{a}，没加载出来，不代表没有卡片。', { a: loadError }) }}</p>
      <button type="button" class="pill primary" @click="reload">{{ $t('重试') }}</button>
    </div>

    <template v-else-if="tab === 'due'">
      <EmptyState v-if="!due.length" icon="sparkles"
        :title="doneCount ? $t('今天复习完了') : $t('今天没有到期的闪卡')"
        :text="doneCount ? $t('这一轮复习完了，共复习 {a} 张，间隔已自动拉长', { a: doneCount }) : $t('还没有到期的闪卡，建一张今天就能复习')"
        :cta-text="$t('新建闪卡')" :secondary-cta-text="$t('看全部卡片')"
        @cta="switchTab('new')" @cta-secondary="switchTab('all')" />
      <template v-else>
        <p class="meta">{{ $t('这一批还剩 {a} 张', { a: due.length }) }}<span v-if="dueTotal > due.length">{{ $t('（今天一共还剩 {a} 张到期，先复习这一批）', { a: dueTotal }) }}</span><span v-if="doneCount"> {{ $t('· 本轮已复习 {a} 张', { a: doneCount }) }}</span></p>
        <div class="card" :class="{ flipped }" role="button" tabindex="0"
          :aria-label="flipped ? $t('答案面，点卡翻回问题') : $t('问题面，点卡看答案')"
          @click="flipCard" @keydown.enter="flipCard" @keydown.space.prevent="flipCard">
          <span class="tag">{{cur.deck || $t('未分组')}} · {{flipped ? $t('答案面') : $t('问题面')}}</span>
          <div class="flip-inner">
            <p v-if="!flipped" class="front">{{ cur.front }}</p>
            <p v-else class="back">{{ cur.back }}</p>
          </div>
          <p class="flip-hint">{{flipped ? $t('点卡翻回问题') : $t('想好了点卡翻面看答案')}}</p>
          <button v-if="!flipped" type="button" class="pill primary" @click.stop="flipped = true">{{ $t('看答案') }}</button>
          <div v-else class="row-acts" @click.stop>
            <button type="button" class="pill" :disabled="busy" @click="grade('forgot')">{{ $t('忘了 · 明天再来') }}</button>
            <button type="button" class="pill" :disabled="busy" @click="grade('hard')">{{ $t('模糊 · {a} 天后', { a: cur.next_hard_days || 3 }) }}</button>
            <button type="button" class="pill primary" :disabled="busy" @click="grade('good')">{{ $t('记住了 · 拉长间隔') }}</button>
          </div>
        </div>
      </template>
    </template>

    <template v-else-if="tab === 'all'">
      <div class="search-row">
        <input v-model="cardQuery" class="search-input" :aria-label="$t('搜闪卡的问题、答案或分组')" :placeholder="$t('搜问题、答案或分组')" @keyup.enter="searchCards" />
        <button type="button" class="pill" @click="searchCards">{{ $t('搜索') }}</button>
        <button v-if="cardQuery" type="button" class="pill" @click="cardQuery = ''; searchCards()">{{ $t('清除') }}</button>
      </div>
      <div v-if="decks.length" class="chips">
        <button type="button" class="chip" :class="{ on: deckFilter === null }" @click="pickDeck(null)">{{ $t('全部') }}</button>
        <button v-for="d in decks" :key="d.deck" type="button" class="chip" :class="{ on: deckFilter === d.deck }"
          @click="pickDeck(d.deck)">{{d.deck || $t('未分组')}} {{d.total}}<span v-if="d.due"> {{ $t('· 到期 {a}', { a: d.due }) }}</span></button>
      </div>
      <EmptyState v-if="!cards.length" icon="doc" :title="appliedQuery ? $t('没搜到这样的卡') : appliedDeck !== null ? $t('这个分组还没有卡') : $t('这里还没有闪卡')"
        :text="appliedQuery ? $t('换个词，或清除搜索看全部') : appliedDeck !== null ? $t('换个分组看看，或新建一张') : $t('新建一张，或在笔记里让 AI 抽卡确认入库')" :cta-text="$t('新建闪卡')" @cta="switchTab('new')" />
      <div v-for="c in cards" :key="c.id" class="row">
        <div class="row-main">
          <span>{{ c.front }}</span>
          <span class="meta">{{ $t('{a} · 已复习 {b} 次', { a: c.deck || $t('未分组'), b: c.reps || 0 }) }}</span>
        </div>
        <button type="button" class="pill small" @click="openEdit(c)">{{ $t('编辑') }}</button>
        <button type="button" class="pill small" :disabled="busyId === c.id" @click="del(c)">{{ $t('删除') }}</button>
      </div>
      <p v-if="moreError" class="err">{{ moreError }} <button type="button" class="pill small" @click="loadMore">{{ $t('重试') }}</button></p>
      <button v-else-if="hasMore" type="button" class="pill more" :disabled="loadingMore" @click="loadMore">
        {{loadingMore ? $t('加载中…') : $t('加载更多')}}</button>
    </template>


    <template v-else-if="tab === 'gen'">
      <div class="form-col wide">
        <p class="meta">{{ $t('挑一篇你的笔记，AI 按你标的要记的点抽卡；草稿先给你看，勾选确认才收进牌组，不自动入库。') }}</p>
        <label>{{ $t('选一篇笔记') }} <input v-model="genQuery" :aria-label="$t('搜笔记标题')" :placeholder="$t('搜笔记标题')" /></label>
        <p v-if="genNotesLoading" class="hint">{{ $t('你的笔记加载中…') }}</p>
        <p v-else-if="genNotesError" class="err">{{ $t('{a}，没加载出来不代表没有笔记。', { a: genNotesError }) }} <button type="button" class="pill small" @click="loadGenNotes(true)">{{ $t('重试') }}</button></p>
        <p v-else-if="!genNotes.length" class="hint">{{ $t('你还没有笔记，先写一篇再来抽卡。') }}</p>
        <p v-else-if="!genFilteredNotes.length" class="hint">{{ $t('没有标题含「{a}」的笔记，换个词或清空搜索。', { a: genQuery }) }}</p>
        <div v-else class="note-pick" role="radiogroup" :aria-label="$t('选一篇笔记')">
          <label v-for="n in genFilteredNotes" :key="n.id" class="note-row">
            <input type="radio" name="gen-note" :value="n.id" v-model.number="genNoteId" />
            <span>{{n.title || $t('无标题')}}</span>
          </label>
        </div>
        <label>{{ $t('抽几张') }} <select v-model.number="genCount"><option v-for="n in [5, 10, 15, 20]" :key="n" :value="n">{{ $t('{a} 张', { a: n }) }}</option></select></label>
        <p v-if="!genNoteId" class="hint">{{ $t('先挑一篇笔记才能生成。') }}</p>
        <button type="button" class="pill primary submit" :disabled="genBusy || genSaving || !genNoteId" @click="startGenerate">
          {{genBusy ? $t('AI 抽卡中…') : $t('让 AI 抽卡')}}</button>
        <p v-if="genError" class="err">{{ genError }}</p>
        <template v-if="genDrafts.length">
          <p class="hint">{{ $t('草稿 {a} 张，还没收进牌组，已勾选 {b} 张。来源《{c}》。', { a: genDrafts.length, b: genPicked.length, c: genSourceTitle || $t('未命名') }) }}</p>
          <label v-for="(c, i) in genDrafts" :key="i" class="draft-row">
            <input type="checkbox" :checked="genPicked.includes(i) || genSaved.includes(i)" :disabled="genSaved.includes(i) || genSaving" @change="toggleGen(i)" />
            <span class="draft-main"><b>{{ c.front }}</b><span v-if="genSaved.includes(i)" class="meta">{{ $t('已收进牌组') }}</span><span class="meta">{{ c.back }}</span>
            <span v-if="c.source_quote" class="meta">{{ $t('原文：{a}', { a: c.source_quote }) }}</span><span v-else-if="c.source_quote_verified === false" class="meta">{{ $t('这张没核到原文句子（依据句不在笔记里，已去掉），答案请自己核对。') }}</span></span>
          </label>
          <button type="button" class="pill primary submit" :disabled="genSaving || genBusy || !genPicked.length" @click="saveGenDrafts">
            {{genSaving ? $t('收进牌组中…') : $t('确认收进牌组（{a} 张）', { a: genPicked.length })}}</button>
        </template>
      </div>
    </template>

    <template v-else-if="tab === 'edit' && editing">
      <div class="form-col">
        <p class="meta">{{ $t('改这张卡的内容，复习进度不会丢（已复习 {a} 次照旧）。', { a: editing.reps || 0 }) }}</p>
        <label>{{ $t('问题面') }}<textarea v-model="editForm.front" rows="3" :aria-label="$t('问题面')" /></label>
        <label>{{ $t('答案面') }}<textarea v-model="editForm.back" rows="4" :aria-label="$t('答案面')" /></label>
        <label>{{ $t('分组（可空）') }}<input v-model="editForm.deck" maxlength="60" :aria-label="$t('分组')" /></label>
        <p v-if="!editForm.front.trim() || !editForm.back.trim()" class="hint">{{ $t('问题和答案都填了才能保存') }}</p>
        <div class="row-acts">
          <button type="button" class="pill primary" :disabled="busy || !editForm.front.trim() || !editForm.back.trim()" @click="saveEdit">
            {{busy ? $t('保存中…') : $t('保存修改')}}</button>
          <button type="button" class="pill" :disabled="busy" @click="switchTab('all')">{{ $t('不改了，回去') }}</button>
        </div>
      </div>
    </template>

    <template v-else>
      <div class="form-col">
        <label>{{ $t('问题面') }}<textarea v-model="form.front" rows="3" :aria-label="$t('只问一个点，如：光合作用的场所是？')" :placeholder="$t('只问一个点，如：光合作用的场所是？')" /></label>
        <label>{{ $t('答案面') }}<textarea v-model="form.back" rows="4" :aria-label="$t('完整但精炼的答案')" :placeholder="$t('完整但精炼的答案')" /></label>
        <label>{{ $t('分组（可空）') }}<input v-model="form.deck" maxlength="60" :aria-label="$t('如 生物')" :placeholder="$t('如 生物')" /></label>
        <p v-if="!form.front.trim() || !form.back.trim()" class="hint">{{ $t('问题和答案都填了才能建卡') }}</p>
        <button type="button" class="pill primary submit" :disabled="busy || !form.front.trim() || !form.back.trim()" @click="create">
          {{busy ? $t('建卡中…') : $t('建好这张卡')}}</button>
      </div>
    </template>
  </div>
</template>

<script setup>
import { t as tr } from '@/i18n/index.js'
import { ref, computed, onMounted } from 'vue'
import { confirmDialog } from '@/utils/confirm.js'
import toast from '@/utils/toast.js'
import api from '@/utils/api.js'
import EmptyState from '@/components/EmptyState.vue'
import { flashcardConfirmPayload } from '@/utils/webPipeline.js'
import { newClientMsgId } from '@/utils/webForward.js'

const tab = ref('due')
const loading = ref(true)
const loadError = ref('')
const due = ref([])
const dueTotal = ref(0)
const doneCount = ref(0) // 本轮已打分数：复习完空态靠它明说，不误报没有卡
const dueLoaded = ref(false) // 切 tab 回来保留本轮状态，不重拉重置
const flipped = ref(false)
const busy = ref(false)
const decks = ref([])
const cards = ref([])
const deckFilter = ref(null)
const cardQuery = ref('')
const appliedQuery = ref('') // 已提交的搜索词：空态认它，不认输入框现值
const appliedDeck = ref(null)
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

async function loadDue(keepDone = false) {
  if (!keepDone) doneCount.value = 0
  loading.value = true; loadError.value = ''
  try {
    const r = await api.get('/flashcards/due')
    due.value = r.data.data?.items || []
    dueTotal.value = r.data.data?.total || 0
    dueLoaded.value = true
    flipped.value = false
  } catch (e) { loadError.value = errMsg(e, tr('今日闪卡加载失败')) }
  loading.value = false
}
let listSeq = 0 // 切分组/搜索/加载更多竞态：旧响应不盖新列表、不拼错组
async function loadAll(more = false) {
  const seq = ++listSeq
  if (!more) { loading.value = true; loadError.value = ''; appliedQuery.value = cardQuery.value.trim(); appliedDeck.value = deckFilter.value }
  try {
    const params = { page: more ? page.value + 1 : 1, limit: 20 }
    // 分页认已提交的搜索词/分组：改字没点搜索就加载更多，不把另一组卡拼进来
    if (appliedDeck.value !== null) params.deck = appliedDeck.value
    if (appliedQuery.value) params.q = appliedQuery.value
    const [r, d] = await Promise.all([
      api.get('/flashcards', { params }),
      more ? Promise.resolve(null) : api.get('/flashcards/decks'),
    ])
    if (seq !== listSeq) return
    const got = r.data.data?.items || []
    cards.value = more ? [...cards.value, ...got] : got
    if (more) page.value += 1; else page.value = 1
    hasMore.value = !!r.data.data?.has_more
    if (d) decks.value = d.data.data?.items || []
    moreError.value = ''
  } catch (e) {
    if (seq !== listSeq) return
    if (more) moreError.value = errMsg(e, tr('更多卡片没加载出来，已看到的还在'))
    else loadError.value = errMsg(e, tr('闪卡加载失败'))
  }
  if (seq === listSeq) { loading.value = false; loadingMore.value = false }
}
function loadMore() { if (loadingMore.value) return; loadingMore.value = true; loadAll(true) }
function pickDeck(d) { deckFilter.value = d; loadAll() }
function searchCards() { loadAll() }
function switchTab(t) {
  tab.value = t
  if (t === 'due') { if (dueLoaded.value) { loading.value = false; loadError.value = '' } else loadDue() }
  else if (t === 'all') loadAll()
  else { loading.value = false; loadError.value = ''; if (t === 'gen') loadGenNotes() }
}
// ── AI 生成：选一篇笔记同步抽卡回草稿，勾选确认逐张收进牌组。
const genNotes = ref([])
const genQuery = ref('')
const genNoteId = ref(null)
const genCount = ref(10)
const genNotesLoading = ref(false)
const genNotesError = ref('')
const genBusy = ref(false)
const genSaving = ref(false)
const genError = ref('')
const genDrafts = ref([])
const genPicked = ref([])
const genSaved = ref([]) // 部分收进成功后已入库下标，不可再勾防重复
const genSourceTitle = ref('')
const genFilteredNotes = computed(() => {
  const kw = genQuery.value.trim().toLowerCase()
  return genNotes.value.filter(n => !kw || (n.title || '').toLowerCase().includes(kw))
})
async function loadGenNotes(force = false) {
  if (genNotesLoading.value || (genNotes.value.length && !force && !genNotesError.value)) return
  genNotesLoading.value = true; genNotesError.value = ''
  try {
    const r = await api.get('/docs', { params: { scope: 'mine' } })
    genNotes.value = Array.isArray(r.data) ? r.data : (r.data?.items || [])
    if (genNoteId.value && !genNotes.value.some(n => n.id === genNoteId.value)) genNoteId.value = null
  } catch (e) { genNotesError.value = errMsg(e, tr('你的笔记没加载出来')) }
  genNotesLoading.value = false
}
function toggleGen(i) {
  if (genSaved.value.includes(i)) return
  genPicked.value = genPicked.value.includes(i)
    ? genPicked.value.filter(x => x !== i) : [...genPicked.value, i]
}
async function startGenerate() {
  if (genBusy.value || genSaving.value || !genNoteId.value) return
  genBusy.value = true; genError.value = '' // 草稿成功才换，失败不毁未收的旧草稿
  const note = genNotes.value.find(n => n.id === genNoteId.value)
  try {
    // 同步抽卡接口（与 AI 出题同形态）：只回草稿不入库，勾选确认才收
    const r = await api.post('/flashcards/generate', { note_id: genNoteId.value, count: genCount.value })
    const items = r.data.data?.items || []
    if (!items.length) genError.value = tr('AI 这次没抽出能用的卡，换一篇或再试一次')
    else {
      genDrafts.value = items; genSaved.value = []
      genPicked.value = items.map((_, i) => i)
      genSourceTitle.value = note?.title || ''
    }
  } catch (e) { genError.value = errMsg(e, tr('AI 抽卡失败，选的笔记还在，点一次重试')) }
  genBusy.value = false
}
async function saveGenDrafts() {
  if (genSaving.value || genBusy.value || !genPicked.value.length) return
  genSaving.value = true; genError.value = ''
  const picked = [...genPicked.value].sort((a, b) => a - b)
  const failed = []
  let saved = 0
  for (const i of picked) {
    try { await api.post('/flashcards', flashcardConfirmPayload(genDrafts.value[i])); saved += 1; genSaved.value = [...genSaved.value, i] }
    catch { failed.push(i) }
  }
  if (saved) { toast.success(tr('收进牌组 {a} 张', { a: saved })); dueLoaded.value = false }
  if (failed.length) {
    genError.value = tr('{a} 张没收进去，草稿还留着，只重试没成的', { a: failed.length })
    genPicked.value = failed
  } else {
    genDrafts.value = []; genPicked.value = []; genSaved.value = []
    switchTab('all')
  }
  genSaving.value = false
}
function reload() { tab.value === 'all' ? loadAll() : loadDue(doneCount.value > 0) }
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
    toast.success(tr('改好了，复习进度照旧'))
    dueLoaded.value = false // 今日队列里可能是旧内容，重拉
    editing.value = null
    switchTab('all')
  } catch (e) { toast.error(errMsg(e, tr('没保存上，改动还在这一页，改好再点一次'))) }
  busy.value = false
}
// 打分幂等键：同一次打分超时重试复用同一个，后端认重不重复
// 推进排程；成功后清掉，下一张/下一档换新键
let pendingGrade = null
async function grade(g) {
  if (busy.value || !cur.value.id) return
  busy.value = true
  if (!pendingGrade || pendingGrade.id !== cur.value.id || pendingGrade.grade !== g)
    pendingGrade = { id: cur.value.id, grade: g, key: newClientMsgId() }
  try {
    await api.post(`/flashcards/${cur.value.id}/grade`,
      { grade: g, client_request_id: pendingGrade.key })
    pendingGrade = null
    due.value.shift(); flipped.value = false
    doneCount.value += 1
    dueTotal.value = Math.max(0, dueTotal.value - 1)
    // 这一批打完但今天还有到期卡：拉下一批；全打完就停在复习完空态，
    // 不再重拉把 dueTotal 归 0 误报「还没有闪卡」
    if (!due.value.length && dueTotal.value > 0) loadDue(true)
  } catch (e) { toast.error(errMsg(e, tr('打分没保存，这张卡还在，点一次重试'))) }
  busy.value = false
}
// 删一张后分页错位：不补位的话「加载更多」会跳过边界上那张卡，
// 分组计数也会停在旧数。补拉当前末页的新进卡并刷新分组。
async function backfillAfterRemove() {
  try {
    const d = await api.get('/flashcards/decks')
    decks.value = d.data.data?.items || []
  } catch { /* 分组刷新失败不挡列表，下次进全部卡片会重拉 */ }
  if (!hasMore.value) return
  const sig = [tab.value, appliedDeck.value, appliedQuery.value, page.value].join('|')
  try {
    const params = { page: page.value, limit: 20 }
    if (appliedDeck.value !== null) params.deck = appliedDeck.value
    if (appliedQuery.value) params.q = appliedQuery.value
    const r = await api.get('/flashcards', { params })
    if (sig !== [tab.value, appliedDeck.value, appliedQuery.value, page.value].join('|')) return
    const known = new Set(cards.value.map(x => x.id))
    const fresh = (r.data.data?.items || []).filter(x => !known.has(x.id))
    if (fresh.length) cards.value = [...cards.value, ...fresh]
    hasMore.value = !!r.data.data?.has_more
  } catch { moreError.value = tr('删掉后下一张没补上，点重试或重新进全部卡片') }
}
async function del(c) {
  try {
    await confirmDialog(tr('删除这张闪卡？删了找不回来。'), tr('确认删除'),
      { confirmButtonText: tr('删除'), cancelButtonText: tr('再想想'), type: 'warning' })
  } catch { return }
  busyId.value = c.id
  try {
    await api.delete(`/flashcards/${c.id}`)
    cards.value = cards.value.filter(x => x.id !== c.id)
    dueLoaded.value = false // 已删卡不能还留在今日队列里
    toast.success(tr('这张卡删掉了'))
    backfillAfterRemove()
  } catch (e) { toast.error(errMsg(e, tr('删除失败，卡片还在'))) }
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
    toast.success(tr('建好了，今天就能复习'))
    dueLoaded.value = false // 新卡要进今日队列，强制重拉
    switchTab('due')
  } catch (e) { toast.error(errMsg(e, tr('建卡失败，填的内容还在，改好重试'))) }
  busy.value = false
}
onMounted(loadDue)
</script>

<style scoped>
.box-page { padding: var(--page-pad-top) 32px 40px; max-width: 860px; margin: 0 auto; box-sizing: border-box; }
.box-head { display: flex; align-items: center; gap: 8px; margin-bottom: 10px; }
.box-back { border: none; background: transparent; font-size: 18px; color: var(--text1); cursor: pointer; padding: 2px var(--sp-1); min-height: 44px; }
.box-title { margin: 0; font-size: 17px; font-weight: var(--fw-xbold); color: var(--text1); flex: 1; font-family: var(--font-display); }
.box-count { font-size: var(--fs-sm); color: var(--text2); }
.box-tip { text-align: center; padding: 24px 0; color: var(--text2); }
.seg { display: inline-flex; border: 1px solid var(--border); border-radius: 999px; padding: 3px; margin-bottom: 10px; flex-wrap: wrap; }
.seg button { border: none; background: transparent; color: var(--text2); border-radius: 999px; padding: 6px 18px; min-height: 40px; cursor: pointer; font-size: var(--fs-sm); font-family: inherit; }
.seg button.on { background: var(--brand-1); color: #fff; }
.meta { font-size: var(--fs-sm); color: var(--text2); }
.card { border: 1px solid var(--border); border-radius: 16px; padding: 16px; color: var(--text1); cursor: pointer; perspective: 900px; }
.card:focus-visible { outline: 2px solid var(--brand-1); outline-offset: 2px; }
.flip-inner { animation: flipIn .32s ease; transform-origin: center; }
@keyframes flipIn { from { transform: rotateY(72deg); opacity: .25; } to { transform: rotateY(0); opacity: 1; } }
@media (prefers-reduced-motion: reduce) { .flip-inner { animation: none; } }
.flip-hint { font-size: var(--fs-xs); color: var(--text2); margin: 4px 0 12px; }
.tag { font-size: var(--fs-xs); color: var(--text2); border: 1px solid var(--border); border-radius: 999px; padding: 1px 9px; }
.front { font-size: var(--fs-lg); line-height: 1.65; margin: 10px 0 6px; white-space: pre-wrap; }
.back { line-height: 1.65; white-space: pre-wrap; border-top: 1px solid var(--border); padding-top: 10px; margin: 10px 0 6px; }
.pill { border: 1px solid var(--border); background: transparent; color: var(--text1); border-radius: 999px; padding: 7px 18px; min-height: 40px; cursor: pointer; font-size: var(--fs-sm); font-family: inherit; }
.pill.primary { background: var(--brand-1); border-color: var(--brand-1); color: #fff; }
.pill.small { padding: 3px 12px; min-height: 40px; flex-shrink: 0; }
.pill.more { margin-top: 16px; }
.pill:disabled { opacity: .55; cursor: default; }
.row-acts { display: flex; gap: 8px; flex-wrap: wrap; }
.search-row { display: flex; gap: 8px; flex-wrap: wrap; margin-bottom: 10px; }
.search-input { flex: 1; min-width: 180px; box-sizing: border-box; border: 1px solid var(--border); background: transparent; color: var(--text1); border-radius: 999px; padding: 8px 16px; min-height: 40px; font-size: var(--fs-sm); font-family: inherit; }
.chips { display: flex; gap: 8px; flex-wrap: wrap; margin-bottom: 10px; }
.chip { border: 1px solid var(--border); background: transparent; color: var(--text2); border-radius: 999px; padding: 5px 14px; min-height: 40px; cursor: pointer; font-family: inherit; font-size: var(--fs-sm); }
.chip.on { background: var(--brand-1); border-color: var(--brand-1); color: #fff; }
.row { display: flex; align-items: center; gap: 10px; padding: 9px var(--sp-1); min-height: 40px; border-bottom: 1px solid var(--border); color: var(--text1); }
.row-main { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 3px; overflow-wrap: anywhere; }
.err { color: var(--text2); font-size: var(--fs-sm); }
.done { text-align: center; padding: 20px 0; color: var(--text1); }
.form-col { display: flex; flex-direction: column; gap: 10px; max-width: 560px; color: var(--text1); }
.form-col label { display: flex; flex-direction: column; gap: 6px; font-size: var(--fs-sm); }
.form-col textarea, .form-col input { border: 1px solid var(--border); background: transparent; color: var(--text1); border-radius: 12px; padding: 10px 14px; font-size: var(--fs-base); font-family: inherit; }
.hint { color: var(--text2); font-size: var(--fs-sm); margin: 0; }
.submit { align-self: flex-start; }
.form-col.wide { max-width: 720px; }
.form-col select { border: 1px solid var(--border); background: transparent; color: var(--text1); border-radius: 12px; padding: 10px 14px; font-size: var(--fs-base); font-family: inherit; }
.note-pick { border: 1px solid var(--border); border-radius: 12px; max-height: min(52dvh, 520px); overflow-y: auto; padding: 4px 10px; }
.form-col .note-row { display: flex; flex-direction: row; align-items: center; gap: 10px; padding: 7px 2px; min-height: 40px; border-bottom: 1px solid var(--border); cursor: pointer; font-size: var(--fs-base); }
.form-col .note-row:last-child { border-bottom: none; }
.note-row input, .draft-row input { width: 18px; height: 18px; flex-shrink: 0; }
.draft-row { display: flex; gap: 10px; align-items: flex-start; padding: 8px 2px; min-height: 40px; border-bottom: 1px solid var(--border); cursor: pointer; }
.draft-main { display: flex; flex-direction: column; gap: 3px; min-width: 0; }
@media (max-width: 900px) { .box-page { padding-left: var(--sp-3); padding-right: var(--sp-3); } .box-count { display: none; } }
@media (max-width: 600px) {
  .seg { display: flex; flex-wrap: nowrap; width: 100%; box-sizing: border-box; }
  .seg button { flex: 1; min-width: 0; padding: 6px 2px; white-space: normal; line-height: 1.25; font-size: 12.5px; }
}

/* 桌面宽屏放宽一档（2026-12-29）：860 在 1920 只占半屏 */
@media (min-width: 1440px) { .box-page { max-width: 1060px; } }
@media (min-width: 1760px) { .box-page { max-width: 1240px; } }
</style>
