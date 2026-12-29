<!-- 题库（网站版第二片对齐 App）：我的题目、错题本、抽题练习作答判分。
     出题在手机 App / AI 里，网站先能练、能看错题。 -->
<template>
  <div class="box-page">
    <div class="box-head">
      <button class="box-back" type="button" @click="$router.back()" aria-label="返回">←</button>
      <h1 class="box-title">题库</h1>
      <span class="box-count">练过的题掌握度会涨，答错进错题本</span>
    </div>
    <div class="seg">
      <button type="button" :class="{ on: tab === 'practice' }" @click="switchTab('practice')">抽题练习</button>
      <button type="button" :class="{ on: tab === 'mine' }" @click="switchTab('mine')">我的题目</button>
      <button type="button" :class="{ on: tab === 'wrong' }" @click="switchTab('wrong')">错题本</button>
      <button type="button" :class="{ on: tab === 'history' }" @click="switchTab('history')">考试记录</button>
      <button type="button" :class="{ on: tab === 'generate' }" @click="switchTab('generate')">AI 出题</button>
    </div>

    <div v-if="loading" class="box-tip">加载中…</div>
    <div v-else-if="loadError && tab !== 'generate'" class="done">
      <p>{{ loadError }}，没加载出来，不代表没有题。</p>
      <button type="button" class="pill primary" @click="switchTab(tab)">重试</button>
    </div>

    <template v-else-if="tab === 'practice'">
      <EmptyState v-if="!queue.length" icon="target" title="没有可练的题"
        text="按主题让 AI 出几道，或从笔记出题到任务中心，确认入库后这里就能练"
        cta-text="去 AI 出题" secondary-cta-text="去任务中心"
        @cta="switchTab('generate')" @cta-secondary="$router.push('/zhiyu/tasks')" />
      <template v-else-if="idx < queue.length">
        <div class="q-nav">
          <button type="button" class="pill small" :disabled="idx === 0" @click="go(idx - 1)">← 上一题</button>
          <p class="q-progress">第 {{ idx + 1 }} / {{ queue.length }} 题 · {{ qtypeLabel(cur.qtype) }}</p>
          <button type="button" class="pill small" :disabled="idx + 1 >= queue.length" @click="go(idx + 1)">下一题 →</button>
        </div>
        <p class="q-stem">{{ cur.stem }}</p>
        <img v-if="cur.stem_image" class="q-img" :src="cur.stem_image" alt="" />
        <div v-if="cur.qtype === 'single' || cur.qtype === 'multiple'" class="opts">
          <button v-for="o in cur.options || []" :key="o.key" type="button" class="opt"
            :class="{ picked: picked.includes(o.key), right: result && answerKeys.includes(o.key), wrong: result && picked.includes(o.key) && !answerKeys.includes(o.key) }"
            :disabled="!!result" @click="togglePick(o.key)">
            <b>{{ o.key }}</b><span>{{ o.text }}</span>
          </button>
        </div>
        <input v-else-if="cur.qtype === 'blank'" v-model="text" class="q-input" aria-label="填你的答案" placeholder="填你的答案" :disabled="!!result" @keyup.enter="submit" />
        <template v-else>
          <p class="hint">先在心里答一遍，再看参考答案自评。</p>
          <p v-if="showAnswer" class="q-answer">参考答案：{{ formatAnswer(cur.qtype, cur.answer) }}</p>
          <button v-if="!showAnswer" type="button" class="pill" @click="showAnswer = true">看参考答案</button>
          <div v-else-if="!result" class="row-acts">
            <button type="button" class="pill primary" :disabled="submitting" @click="submitEssay(true)">我答对了</button>
            <button type="button" class="pill" :disabled="submitting" @click="submitEssay(false)">没答对</button>
          </div>
        </template>
        <div v-if="result" class="result" :class="{ ok: result.correct, bad: result.correct === false }">
          <b>{{ result.correct ? '答对了' : '答错了' }}</b>
          <span>正确答案：{{ formatAnswer(cur.qtype, result.answer) }}</span>
          <div v-if="result.explanation" class="result-exp-block">
            <span class="result-exp-label">解析</span>
            <span class="result-exp">{{ result.explanation }}</span>
          </div>
          <div class="row-acts">
            <button v-if="cur.source_quote" type="button" class="pill" @click="quoteOpen = true">原文依据</button>
            <button type="button" class="pill primary" @click="next">{{ idx + 1 < queue.length ? '下一题' : '练完了，看成绩' }}</button>
          </div>
        </div>
        <div v-if="quoteOpen && cur.source_quote" class="quote-overlay" role="dialog" aria-modal="true" aria-label="原文依据" @click.self="quoteOpen = false">
          <div class="quote-panel" v-trap="() => quoteOpen = false">
            <div class="quote-head">
              <b>原文依据</b>
              <span class="row-acts">
                <button type="button" class="pill small" aria-label="缩小原文" @click="quoteZoom = Math.max(14, quoteZoom - 2)">A-</button>
                <button type="button" class="pill small" aria-label="放大原文" @click="quoteZoom = Math.min(28, quoteZoom + 2)">A+</button>
                <button type="button" class="pill small" @click="quoteOpen = false">关掉，回到这道题</button>
              </span>
            </div>
            <p class="quote-body" :style="{ fontSize: quoteZoom + 'px' }"><mark>{{ cur.source_quote }}</mark></p>
            <p v-if="cur.knowledge_tag" class="hint">知识点：{{ cur.knowledge_tag }}</p>
          </div>
        </div>
        <button v-if="!result && cur.qtype !== 'essay'" type="button" class="pill primary submit" :disabled="submitting" @click="submit">{{ submitting ? '提交中…' : '提交' }}</button>
      </template>
      <div v-else class="done">
        <p>这一轮练完了，答对 {{ rightCount }} / {{ queue.length }} 题。</p>
        <button type="button" class="pill primary" @click="loadPractice">再抽一轮</button>
      </div>
    </template>

    <template v-else-if="tab === 'history'">
      <template v-if="histDetail">
        <button type="button" class="pill" @click="histDetail = null">← 回到考试记录</button>
        <p class="q-progress">{{ sessionWhen(histDetail) }} · {{ sessionSummary(histDetail) }}</p>
        <EmptyState v-if="!histItems.length" icon="target" title="这场没有作答记录" text="交卷时没答的题不会留作答" />
        <div v-for="(it, i) in histItems" :key="it.attempt_id" class="hist-item">
          <p class="q-progress">第 {{ i + 1 }} 题 · {{ qtypeLabel(it.qtype) }} · {{ verdictLabel(it) }}</p>
          <p class="q-stem">{{ it.stem || '这道题已经被删了，作答还留着' }}</p>
          <p v-for="o in it.options || []" :key="o.key" class="hist-opt"><b>{{ o.key }}</b> {{ o.text }}</p>
          <p>你的作答：{{ givenLabel(it) }}</p>
          <p>正确答案：{{ formatAnswer(it.qtype, it.answer) }}</p>
          <p v-if="it.ai_score != null">AI 判分：{{ it.ai_score }} 分</p>
          <p v-if="it.ai_comment" class="result-exp">AI 评语：{{ it.ai_comment }}</p>
          <p v-if="it.explanation" class="result-exp">解析：{{ it.explanation }}</p>
          <p v-if="inkNote(it)" class="hint">{{ inkNote(it) }}</p>
        </div>
      </template>
      <template v-else>
        <div v-if="histError" class="done">
          <p>{{ histError }}</p>
          <button type="button" class="pill primary" @click="loadHistory">重试</button>
        </div>
        <EmptyState v-else-if="!sessions.length" icon="target" title="还没有考试记录"
          text="在 App 里考完一场交卷后，这里就能回看每一场" />
        <button v-for="s in sessions" :key="s.session_id" type="button" class="hist-row" @click="openSession(s)">
          <span class="hist-when">{{ sessionWhen(s) }}</span>
          <span>{{ sessionSummary(s) }}</span>
        </button>
      </template>
    </template>

    <template v-else-if="tab === 'generate'">
      <div class="form-col">
        <label>主题 / 知识点<input v-model="genTopic" maxlength="60" aria-label="如 二次函数顶点式" placeholder="如 二次函数顶点式" /></label>
        <label>出几道
          <select v-model.number="genCount"><option v-for="n in [3, 5, 10]" :key="n" :value="n">{{ n }} 道</option></select>
        </label>
        <p v-if="!genTopic.trim()" class="hint">写个主题才能出题；草稿先给你看，确认才入库</p>
        <button type="button" class="pill primary submit" :disabled="generating || !genTopic.trim()" @click="generate">
          {{ generating ? 'AI 出题中…' : '让 AI 出题' }}</button>
      </div>
      <p v-if="genError && !drafts.length" class="err">{{ genError }}</p>
      <template v-if="drafts.length">
        <p class="q-progress">草稿 {{ drafts.length }} 道，还没入库。勾选要留下的：</p>
        <label v-for="(d, i) in drafts" :key="i" class="draft">
          <input type="checkbox" v-model="draftPicked" :value="i" />
          <span><b>{{ qtypeLabel(d.qtype) }}</b> {{ d.stem }}
            <span v-for="o in d.options || []" :key="o.key" class="draft-opt"><b>{{ o.key }}</b> {{ o.text }}</span>
            <span class="draft-ans">答案：{{ formatAnswer(d.qtype, d.answer) }}</span>
            <span v-if="d.explanation" class="draft-exp">解析：{{ d.explanation }}</span>
            <span v-if="d.source_quote" class="draft-exp">原文依据：{{ d.source_quote }}</span></span>
        </label>
        <p v-if="genError" class="err">{{ genError }}</p>
        <button type="button" class="pill primary submit" :disabled="savingDrafts || !draftPicked.length" @click="saveDrafts">
          {{ savingDrafts ? '入库中…' : `确认入库（${draftPicked.length} 道）` }}</button>
      </template>
    </template>

    <template v-else>
      <div v-if="tab === 'wrong'" class="chips">
        <select v-model="wrongStatus" aria-label="错题状态" @change="refilterWrong">
          <option value="all">全部错题</option><option value="due">到期该重做</option><option value="upcoming">还没到期</option>
        </select>
        <select v-model="wrongQtype" aria-label="题型" @change="refilterWrong">
          <option value="">全部题型</option><option value="single">单选</option><option value="multiple">多选</option>
          <option value="blank">填空</option><option value="essay">简答</option>
        </select>
      </div>
      <EmptyState v-if="!items.length" icon="target" :title="tab === 'wrong' ? '错题本是空的' : '还没有题目'"
        :text="tab === 'wrong' ? (wrongStatus !== 'all' || wrongQtype ? '这个筛选下没有错题，换个筛选看看' : '答错的题会自动收进来，练到掌握就消失') : '按主题让 AI 出几道，确认入库后这里就能看到'"
        :cta-text="tab === 'wrong' ? '去抽题练习' : '去 AI 出题'"
        @cta="switchTab(tab === 'wrong' ? 'practice' : 'generate')" />
      <div v-for="q in items" :key="q.id" class="q-row">
        <span class="q-tag">{{ qtypeLabel(q.qtype) }}</span>
        <span class="q-row-stem">{{ q.stem }}</span>
        <template v-if="tab === 'wrong'">
          <button type="button" class="pill small primary" @click="redoWrong(q)">重做</button>
          <button type="button" class="pill small" :disabled="busyId === q.id" @click="wrongAction(q, 'mastered')">标掌握</button>
          <button type="button" class="pill small" :disabled="busyId === q.id" @click="wrongAction(q, 'remove')">移出</button>
          <button type="button" class="pill small" :disabled="busyId === q.id" @click="deleteWrong(q)">删除</button>
        </template>
      </div>
      <p v-if="moreError" class="err">{{ moreError }} <button type="button" class="pill small" @click="loadMore">重试</button></p>
      <button v-else-if="hasMore" type="button" class="pill more" :disabled="loadingMore" @click="loadMore">
        {{ loadingMore ? '加载中…' : '加载更多' }}</button>
    </template>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { confirmDialog } from '@/utils/confirm.js'
import { useRoute } from 'vue-router'
import toast from '@/utils/toast.js'
import api from '@/utils/api.js'
import { qtypeLabel, formatAnswer, buildGiven } from '@/utils/webSync2.js'
import { normalizeSessions, sessionSummary, sessionWhen, normalizeDetailItems, verdictLabel, givenLabel, inkNote, examHistoryErrorMsg } from '@/utils/webExamHistory.js'
import EmptyState from '@/components/EmptyState.vue'

const route = useRoute()
const tab = ref(['practice', 'mine', 'wrong', 'history', 'generate'].includes(route.query.tab) ? route.query.tab : 'practice')
const loading = ref(true)
const items = ref([])
const page = ref(1)
const hasMore = ref(false)
const queue = ref([])
const idx = ref(0)
// 每题作答单独存：横向翻上一题/下一题、看依据回来，都保留原样
const answers = ref({})
const blankAnswer = () => ({ picked: [], text: '', result: null, showAnswer: false })
const curAns = computed(() => answers.value[idx.value] || blankAnswer())
const picked = computed({ get: () => curAns.value.picked, set: v => { ensureAns().picked = v } })
const text = computed({ get: () => curAns.value.text, set: v => { ensureAns().text = v } })
const result = computed({ get: () => curAns.value.result, set: v => { ensureAns().result = v } })
const showAnswer = computed({ get: () => curAns.value.showAnswer, set: v => { ensureAns().showAnswer = v } })
function ensureAns() {
  if (!answers.value[idx.value]) answers.value[idx.value] = blankAnswer()
  return answers.value[idx.value]
}
const quoteOpen = ref(false)
const quoteZoom = ref(17)
const rightCount = ref(0)
const sessions = ref([])
const histDetail = ref(null)
const histItems = ref([])
const histError = ref('')
const loadError = ref('')
const submitting = ref(false)
const loadingMore = ref(false)
const moreError = ref('')
const busyId = ref(null)
const wrongStatus = ref('all')
const wrongQtype = ref('')
const genTopic = ref('')
const genCount = ref(5)
const generating = ref(false)
const drafts = ref([])
const draftPicked = ref([])
const savingDrafts = ref(false)
const genError = ref('')
const cur = computed(() => queue.value[idx.value] || {})
const answerKeys = computed(() => Array.isArray(result.value?.answer) ? result.value.answer : [result.value?.answer])
const errMsg = (e, d) => e?.response?.data?.error?.message || e?.response?.data?.error || d

async function loadPractice() {
  loading.value = true; loadError.value = ''
  try {
    const r = await api.get('/questions/draw', { params: { count: 10 } })
    queue.value = r.data.data?.items || []
    idx.value = 0; rightCount.value = 0; answers.value = {}; quoteOpen.value = false
  } catch (e) { loadError.value = errMsg(e, '抽题失败') }
  loading.value = false
}
async function loadList(more = false) {
  if (!more) { loading.value = true; loadError.value = '' }
  try {
    const path = tab.value === 'wrong' ? '/questions/wrong-book' : '/questions'
    const params = { page: more ? page.value + 1 : 1, limit: 20 }
    if (tab.value === 'wrong') {
      params.status = wrongStatus.value
      if (wrongQtype.value) params.qtype = wrongQtype.value
    }
    const r = await api.get(path, { params })
    const got = r.data.data?.items || []
    items.value = more ? [...items.value, ...got] : got
    if (more) page.value += 1; else page.value = 1
    hasMore.value = !!r.data.data?.has_more
    moreError.value = ''
  } catch (e) {
    if (more) moreError.value = errMsg(e, '更多题目没加载出来，已看到的还在')
    else loadError.value = errMsg(e, '题目加载失败')
  }
  loading.value = false; loadingMore.value = false
}
function refilterWrong() { loadList() }
function switchTab(t) {
  tab.value = t; page.value = 1; histDetail.value = null; loadError.value = ''
  if (t === 'practice') loadPractice()
  else if (t === 'history') loadHistory()
  else if (t === 'generate') loading.value = false
  else loadList()
}
async function loadHistory() {
  loading.value = true; histError.value = ''
  try {
    const r = await api.get('/questions/exam-sessions')
    sessions.value = normalizeSessions(r.data.data)
  } catch (e) { histError.value = examHistoryErrorMsg(e?.response?.status, errMsg(e, '')) }
  loading.value = false
}
async function openSession(s) {
  loading.value = true
  try {
    const r = await api.get(`/questions/exam-sessions/${s.session_id}`)
    histDetail.value = { ...s, ...r.data.data }
    histItems.value = normalizeDetailItems(r.data.data)
  } catch (e) { toast.error(examHistoryErrorMsg(e?.response?.status, errMsg(e, ''))) }
  loading.value = false
}
function loadMore() { if (loadingMore.value) return; loadingMore.value = true; loadList(true) }
function go(i) { if (i >= 0 && i < queue.value.length) { idx.value = i; quoteOpen.value = false } }
function togglePick(k) {
  if (cur.value.qtype === 'single') picked.value = [k]
  else picked.value = picked.value.includes(k) ? picked.value.filter(x => x !== k) : [...picked.value, k]
}
async function postAttempt(body) {
  if (submitting.value || result.value) return
  submitting.value = true
  try {
    const r = await api.post(`/questions/${cur.value.id}/attempts`, body)
    result.value = r.data.data
    if (result.value.correct) rightCount.value += 1
  } catch (e) { toast.error(errMsg(e, '提交失败，答案还在，点一次重试')) }
  submitting.value = false
}
function submit() {
  if ((cur.value.qtype === 'single' || cur.value.qtype === 'multiple') && !picked.value.length) { toast.error('先选一个答案'); return }
  if (cur.value.qtype === 'blank' && !text.value.trim()) { toast.error('先填答案'); return }
  postAttempt(buildGiven(cur.value.qtype, { picked: cur.value.qtype === 'single' ? picked.value[0] : picked.value, text: text.value }))
}
const submitEssay = (ok) => postAttempt(buildGiven('essay', { selfRated: ok }))
function next() { idx.value += 1; quoteOpen.value = false }
function redoWrong(q) {
  queue.value = [q]; idx.value = 0; rightCount.value = 0; answers.value = {}; quoteOpen.value = false
  tab.value = 'practice'; loadError.value = ''; loading.value = false
}
async function wrongAction(q, action) {
  busyId.value = q.id
  try {
    await api.post(`/questions/${q.id}/wrong-book/action`, { action })
    items.value = items.value.filter(x => x.id !== q.id)
    toast.success(action === 'mastered' ? '标为掌握，题还在题库里' : '已移出错题本，题还在题库里')
  } catch (e) { toast.error(errMsg(e, '没成功，这道题还在错题本里')) }
  busyId.value = null
}
async function deleteWrong(q) {
  try {
    await confirmDialog('删除这道题？题和作答记录一起删，找不回来。只想移出错题本请点「移出」。', '确认删除',
      { confirmButtonText: '删除', cancelButtonText: '再想想', type: 'warning' })
  } catch { return }
  busyId.value = q.id
  try { await api.post(`/questions/${q.id}/wrong-book/action`, { action: 'delete' }); items.value = items.value.filter(x => x.id !== q.id); toast.success('这道题删掉了') }
  catch (e) { toast.error(errMsg(e, '删除失败，这道题还在')) }
  busyId.value = null
}
async function generate() {
  if (generating.value || !genTopic.value.trim()) return
  generating.value = true; genError.value = ''
  try {
    const r = await api.post('/questions/generate', { topic: genTopic.value.trim(), count: genCount.value })
    drafts.value = r.data.data?.items || []
    draftPicked.value = drafts.value.map((_, i) => i)
    if (!drafts.value.length) genError.value = 'AI 这次没出出能用的题，换个主题或再试一次'
  } catch (e) { genError.value = errMsg(e, 'AI 出题失败，主题还在，点一次重试') }
  generating.value = false
}
async function saveDrafts() {
  if (savingDrafts.value || !draftPicked.value.length) return
  savingDrafts.value = true; genError.value = ''
  const picked = [...draftPicked.value].sort((a, b) => a - b)
  const failed = []
  let saved = 0
  for (const i of picked) {
    const d = drafts.value[i]
    try {
      await api.post('/questions', {
        stem: d.stem, qtype: d.qtype, options: d.options, answer: d.answer,
        explanation: d.explanation, source_quote: d.source_quote,
        source_anchor: d.source_anchor, knowledge_tag: d.knowledge_tag,
        difficulty: d.difficulty, source_type: d.source_type, source_id: d.source_id,
      })
      saved += 1
    } catch { failed.push(i) }
  }
  if (saved) toast.success(`入库 ${saved} 道题`)
  if (failed.length) {
    genError.value = `${failed.length} 道没入库，草稿还留着，只重试没成的`
    draftPicked.value = failed
  } else {
    drafts.value = []; draftPicked.value = []
    switchTab('mine')
  }
  savingDrafts.value = false
}
onMounted(() => switchTab(tab.value))
</script>

<style scoped>
.box-page { padding: var(--page-pad-top) 32px 76px; max-width: 860px; margin: 0 auto; box-sizing: border-box; }
.box-head { display: flex; align-items: center; gap: 10px; margin-bottom: var(--sp-4); }
.box-back { border: none; background: transparent; font-size: 18px; color: var(--text1); cursor: pointer; padding: 2px var(--sp-1); }
.box-title { margin: 0; font-size: var(--title-sm); font-weight: 800; color: var(--text1); flex: 1; font-family: var(--font-display); }
.box-count { font-size: var(--fs-sm); color: var(--text2); }
.box-tip { text-align: center; padding: 44px 0; color: var(--text2); }
.seg { display: inline-flex; border: 1px solid var(--border); border-radius: 999px; padding: 3px; margin-bottom: var(--sp-4); flex-wrap: wrap; }
.seg button { border: none; background: transparent; color: var(--text2); border-radius: 999px; padding: 6px 18px; cursor: pointer; font-size: var(--fs-sm); font-family: inherit; }
.seg button.on { background: var(--brand-1); color: #fff; }
.q-progress { color: var(--text2); font-size: var(--fs-sm); margin: 0; }
.q-nav { display: flex; align-items: center; justify-content: space-between; gap: 10px; margin-bottom: 6px; }
.q-nav .pill:disabled { opacity: .4; }
.result-exp-block { border-top: 1px dashed var(--border); padding-top: 8px; margin-top: 2px; display: flex; flex-direction: column; gap: 4px; }
.result-exp-label { font-size: var(--fs-xs); font-weight: 800; letter-spacing: .2em; color: var(--text2); }
.quote-overlay { position: fixed; inset: 0; z-index: 60; background: rgba(0,0,0,.45); display: flex; align-items: center; justify-content: center; padding: 18px; box-sizing: border-box; }
.quote-panel { background: var(--card-bg, #fff); color: var(--text1); border: 1px solid var(--border); border-radius: 16px; padding: 18px; max-width: 560px; width: 100%; max-height: 82dvh; overflow: auto; box-sizing: border-box; }
.quote-head { display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap; margin-bottom: 12px; }
.quote-body { line-height: 1.9; white-space: pre-wrap; margin: 0; }
.quote-body mark { background: rgba(255, 213, 79, .45); color: inherit; padding: 2px 4px; border-radius: 4px; }
.draft-opt { display: block; color: var(--text1); font-size: var(--fs-sm); }
.draft-exp { display: block; color: var(--text2); font-size: var(--fs-sm); }
.q-stem { font-size: var(--fs-lg); line-height: 1.8; color: var(--text1); white-space: pre-wrap; }
.q-img { max-width: 100%; border-radius: 10px; }
.opts { display: flex; flex-direction: column; gap: 8px; margin: 14px 0; }
.opt { display: flex; gap: 12px; align-items: flex-start; text-align: left; padding: 12px 16px; border: 1px solid var(--border); border-radius: 12px; background: transparent; color: var(--text1); cursor: pointer; font-family: inherit; font-size: var(--fs-base); }
.opt.picked { border-color: var(--brand-1); }
.opt.right { border-color: #2e7d4f; background: rgba(46, 125, 79, .08); }
.opt.wrong { border-color: #cf3a3a; background: rgba(207, 58, 58, .08); }
.q-input { width: 100%; box-sizing: border-box; border: 1px solid var(--border); background: transparent; color: var(--text1); border-radius: 12px; padding: 12px 16px; font-size: var(--fs-base); font-family: inherit; margin: 10px 0; }
.hint { color: var(--text2); font-size: var(--fs-sm); }
.q-answer { color: var(--text1); line-height: 1.7; white-space: pre-wrap; }
.pill { border: 1px solid var(--border); background: transparent; color: var(--text1); border-radius: 999px; padding: 7px 18px; cursor: pointer; font-size: var(--fs-sm); font-family: inherit; }
.pill.primary { background: var(--brand-1); border-color: var(--brand-1); color: #fff; }
.pill.small { padding: 3px 12px; flex-shrink: 0; }
.pill.submit { margin-top: 6px; }
.pill.more { margin-top: 16px; }
.row-acts { display: flex; gap: 8px; }
.result { display: flex; flex-direction: column; gap: 6px; margin-top: 16px; padding: 14px 16px; border-radius: 12px; color: var(--text1); }
.result.ok { background: rgba(46, 125, 79, .09); }
.result.bad { background: rgba(207, 58, 58, .09); }
.result-exp { color: var(--text2); line-height: 1.7; white-space: pre-wrap; }
.result .pill { align-self: flex-start; margin-top: 6px; }
.done { text-align: center; padding: 36px 0; color: var(--text1); }
.hist-row { display: flex; flex-direction: column; align-items: flex-start; gap: 4px; width: 100%; text-align: left; padding: 13px var(--sp-1); border: none; border-bottom: 1px solid var(--border); background: transparent; color: var(--text1); cursor: pointer; font-family: inherit; font-size: var(--fs-base); }
.hist-when { font-weight: 700; }
.hist-item { padding: 14px 0; border-bottom: 1px solid var(--border); color: var(--text1); line-height: 1.7; }
.hist-opt { margin: 2px 0; color: var(--text2); }
.q-row { display: flex; align-items: center; gap: 12px; padding: 11px var(--sp-1); border-bottom: 1px solid var(--border); }
.q-tag { font-size: var(--fs-xs); color: var(--text2); border: 1px solid var(--border); border-radius: 999px; padding: 1px 9px; flex-shrink: 0; }
.q-row-stem { flex: 1; color: var(--text1); overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.pill:disabled { opacity: .55; cursor: default; }
.chips { display: flex; gap: 8px; flex-wrap: wrap; margin-bottom: 12px; }
.chips select { border: 1px solid var(--border); background: transparent; color: var(--text1); border-radius: 999px; padding: 7px 14px; min-height: 40px; font-size: var(--fs-sm); font-family: inherit; }
.err { color: var(--text2); font-size: var(--fs-sm); }
.form-col { display: flex; flex-direction: column; gap: 14px; max-width: 560px; color: var(--text1); }
.form-col label { display: flex; flex-direction: column; gap: 6px; font-size: var(--fs-sm); }
.form-col input, .form-col select { border: 1px solid var(--border); background: transparent; color: var(--text1); border-radius: 12px; padding: 10px 14px; font-size: var(--fs-base); font-family: inherit; }
.draft { display: flex; gap: 10px; align-items: flex-start; padding: 12px var(--sp-1); border-bottom: 1px solid var(--border); color: var(--text1); line-height: 1.7; cursor: pointer; }
.draft input { margin-top: 5px; width: 18px; height: 18px; flex-shrink: 0; }
.draft-ans { display: block; color: var(--text2); font-size: var(--fs-sm); }
.q-row { flex-wrap: wrap; }
.form-col .pill { align-self: flex-start; }
@media (max-width: 600px) {
  .seg { display: flex; width: 100%; box-sizing: border-box; }
  .seg button { flex: 1; padding: 6px 2px; white-space: nowrap; }
  .q-row-stem { flex-basis: calc(100% - 70px); white-space: normal; }
}
@media (max-width: 900px) { .box-page { padding-left: var(--sp-3); padding-right: var(--sp-3); } .box-count { display: none; } }

/* 桌面宽屏放宽一档（2026-12-29）：860 在 1920 只占半屏 */
@media (min-width: 1440px) { .box-page { max-width: 1060px; } }
@media (min-width: 1760px) { .box-page { max-width: 1240px; } }
</style>
