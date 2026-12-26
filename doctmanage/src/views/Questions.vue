<!-- 题库（网站版第二片对齐 App）：我的题目、错题本、抽题练习作答判分。
     出题在手机 App / AI 里，网站先能练、能看错题。 -->
<template>
  <div class="box-page">
    <div class="box-head">
      <button class="box-back" type="button" @click="$router.back()">←</button>
      <h1 class="box-title">题库</h1>
      <span class="box-count">练过的题掌握度会涨，答错进错题本</span>
    </div>
    <div class="seg">
      <button type="button" :class="{ on: tab === 'practice' }" @click="switchTab('practice')">抽题练习</button>
      <button type="button" :class="{ on: tab === 'mine' }" @click="switchTab('mine')">我的题目</button>
      <button type="button" :class="{ on: tab === 'wrong' }" @click="switchTab('wrong')">错题本</button>
      <button type="button" :class="{ on: tab === 'history' }" @click="switchTab('history')">考试记录</button>
    </div>

    <div v-if="loading" class="box-tip">加载中…</div>

    <template v-else-if="tab === 'practice'">
      <EmptyState v-if="!queue.length" icon="target" title="没有可练的题"
        text="在手机 App 里从笔记出题，或让 AI 出题确认入库，这里就能练" />
      <template v-else-if="idx < queue.length">
        <p class="q-progress">第 {{ idx + 1 }} / {{ queue.length }} 题 · {{ qtypeLabel(cur.qtype) }}</p>
        <p class="q-stem">{{ cur.stem }}</p>
        <img v-if="cur.stem_image" class="q-img" :src="cur.stem_image" alt="" />
        <div v-if="cur.qtype === 'single' || cur.qtype === 'multiple'" class="opts">
          <button v-for="o in cur.options || []" :key="o.key" type="button" class="opt"
            :class="{ picked: picked.includes(o.key), right: result && answerKeys.includes(o.key), wrong: result && picked.includes(o.key) && !answerKeys.includes(o.key) }"
            :disabled="!!result" @click="togglePick(o.key)">
            <b>{{ o.key }}</b><span>{{ o.text }}</span>
          </button>
        </div>
        <input v-else-if="cur.qtype === 'blank'" v-model="text" class="q-input" placeholder="填你的答案" :disabled="!!result" @keyup.enter="submit" />
        <template v-else>
          <p class="hint">先在心里答一遍，再看参考答案自评。</p>
          <p v-if="showAnswer" class="q-answer">参考答案：{{ formatAnswer(cur.qtype, cur.answer) }}</p>
          <button v-if="!showAnswer" type="button" class="pill" @click="showAnswer = true">看参考答案</button>
          <div v-else-if="!result" class="row-acts">
            <button type="button" class="pill primary" @click="submitEssay(true)">我答对了</button>
            <button type="button" class="pill" @click="submitEssay(false)">没答对</button>
          </div>
        </template>
        <div v-if="result" class="result" :class="{ ok: result.correct, bad: result.correct === false }">
          <b>{{ result.correct ? '答对了' : '答错了' }}</b>
          <span>正确答案：{{ formatAnswer(cur.qtype, result.answer) }}</span>
          <span v-if="result.explanation" class="result-exp">{{ result.explanation }}</span>
          <button type="button" class="pill primary" @click="next">{{ idx + 1 < queue.length ? '下一题' : '练完了' }}</button>
        </div>
        <button v-else-if="cur.qtype !== 'essay'" type="button" class="pill primary submit" @click="submit">提交</button>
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

    <template v-else>
      <EmptyState v-if="!items.length" icon="target" :title="tab === 'wrong' ? '错题本是空的' : '还没有题目'"
        :text="tab === 'wrong' ? '答错的题会自动收进来，练到掌握就消失' : '在手机 App 里从笔记出题，这里就能看到'" />
      <div v-for="q in items" :key="q.id" class="q-row">
        <span class="q-tag">{{ qtypeLabel(q.qtype) }}</span>
        <span class="q-row-stem">{{ q.stem }}</span>
        <button v-if="tab === 'wrong'" type="button" class="pill small" @click="deleteWrong(q)">删除这道题</button>
      </div>
      <button v-if="hasMore" type="button" class="pill more" @click="loadMore">加载更多</button>
    </template>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { useRoute } from 'vue-router'
import toast from '@/utils/toast.js'
import api from '@/utils/api.js'
import { qtypeLabel, formatAnswer, buildGiven } from '@/utils/webSync2.js'
import { normalizeSessions, sessionSummary, sessionWhen, normalizeDetailItems, verdictLabel, givenLabel, inkNote, examHistoryErrorMsg } from '@/utils/webExamHistory.js'
import EmptyState from '@/components/EmptyState.vue'

const route = useRoute()
const tab = ref(['practice', 'mine', 'wrong', 'history'].includes(route.query.tab) ? route.query.tab : 'practice')
const loading = ref(true)
const items = ref([])
const page = ref(1)
const hasMore = ref(false)
const queue = ref([])
const idx = ref(0)
const picked = ref([])
const text = ref('')
const result = ref(null)
const showAnswer = ref(false)
const rightCount = ref(0)
const sessions = ref([])
const histDetail = ref(null)
const histItems = ref([])
const histError = ref('')
const cur = computed(() => queue.value[idx.value] || {})
const answerKeys = computed(() => Array.isArray(result.value?.answer) ? result.value.answer : [result.value?.answer])
const errMsg = (e, d) => e?.response?.data?.error?.message || e?.response?.data?.error || d

async function loadPractice() {
  loading.value = true
  try {
    const r = await api.get('/questions/draw', { params: { count: 10 } })
    queue.value = r.data.data?.items || []
    idx.value = 0; rightCount.value = 0; resetAnswer()
  } catch (e) { toast.error(errMsg(e, '抽题失败')) }
  loading.value = false
}
async function loadList(more = false) {
  loading.value = !more
  try {
    const path = tab.value === 'wrong' ? '/questions/wrong-book' : '/questions'
    const r = await api.get(path, { params: { page: page.value, limit: 20 } })
    const got = r.data.data?.items || []
    items.value = more ? [...items.value, ...got] : got
    hasMore.value = !!r.data.data?.has_more
  } catch (e) { toast.error(errMsg(e, '题目加载失败')) }
  loading.value = false
}
function switchTab(t) { tab.value = t; page.value = 1; histDetail.value = null; t === 'practice' ? loadPractice() : t === 'history' ? loadHistory() : loadList() }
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
function loadMore() { page.value += 1; loadList(true) }
function resetAnswer() { picked.value = []; text.value = ''; result.value = null; showAnswer.value = false }
function togglePick(k) {
  if (cur.value.qtype === 'single') picked.value = [k]
  else picked.value = picked.value.includes(k) ? picked.value.filter(x => x !== k) : [...picked.value, k]
}
async function postAttempt(body) {
  try {
    const r = await api.post(`/questions/${cur.value.id}/attempts`, body)
    result.value = r.data.data
    if (result.value.correct) rightCount.value += 1
  } catch (e) { toast.error(errMsg(e, '提交失败')) }
}
function submit() {
  if ((cur.value.qtype === 'single' || cur.value.qtype === 'multiple') && !picked.value.length) { toast.error('先选一个答案'); return }
  if (cur.value.qtype === 'blank' && !text.value.trim()) { toast.error('先填答案'); return }
  postAttempt(buildGiven(cur.value.qtype, { picked: cur.value.qtype === 'single' ? picked.value[0] : picked.value, text: text.value }))
}
const submitEssay = (ok) => postAttempt(buildGiven('essay', { selfRated: ok }))
function next() { idx.value += 1; resetAnswer() }
async function deleteWrong(q) {
  try { await api.post(`/questions/${q.id}/wrong-book/action`, { action: 'delete' }); items.value = items.value.filter(x => x.id !== q.id); toast.success('这道题删掉了') }
  catch (e) { toast.error(errMsg(e, '删除失败')) }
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
.q-progress { color: var(--text2); font-size: var(--fs-sm); }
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
@media (max-width: 900px) { .box-page { padding-left: var(--sp-3); padding-right: var(--sp-3); } .box-count { display: none; } }
</style>
