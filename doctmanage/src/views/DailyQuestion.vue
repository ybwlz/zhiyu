<!-- 每日一问：一张安静的纸卡 + 回答区 + 往期 -->
<template>
  <div class="dq-page">
    <header class="dq-head">
      <span class="dq-kicker">每日一问</span>
      <span class="dq-head-right">
        <span v-if="auth.isLogin && streak" class="dq-streak" title="连续答题天数">
          <AppIcon name="flame" /> 连续答题 {{ streak.streak }} 天
          <span class="dq-streak-total">累计 {{ streak.total_days }} 天</span>
        </span>
        <span class="dq-date">{{ formatDate(question?.qdate) || todayLabel }}</span>
      </span>
    </header>

    <button v-if="viewingPast" type="button" class="dq-back" @click="backToToday">
      ‹ 返回今日一问
    </button>

    <section v-if="question" class="q-block">
      <h1 class="q-title">{{ question.title }}</h1>
      <p v-if="question.body" class="q-body">{{ question.body }}</p>
      <p class="q-meta">{{ question.answer_count || 0 }} 人已答 · 每人最多 3 条 · 回答 +2 知屿币</p>
      <div class="q-actions">
        <button type="button" class="q-share" @click="shareQuestion"><AppIcon name="link" /> 分享这道题</button>
      </div>

      <div v-if="myAnswers.length > 1" class="q-mine">
        <span class="q-mine-tag">你当时答了</span>
        <p v-for="m in myAnswers" :key="m.id" class="q-mine-text">{{ m.content }}</p>
      </div>

      <div v-if="auth.isLogin" class="q-compose">
        <textarea
          v-model="draft"
          rows="3"
          maxlength="2000"
          placeholder="说说你的看法…"
        ></textarea>
        <div class="q-compose-foot">
          <span class="cnt">{{ draft.trim().length }}/2000</span>
          <button type="button" class="q-submit" :disabled="!canSubmit || sending" @click="submit">
            {{ sending ? '发送中…' : '提交回答' }}
          </button>
        </div>
      </div>
      <div v-else class="q-login">
        <span>登录后可回答</span>
        <button type="button" @click="router.push('/login')">去登录</button>
      </div>
    </section>
    <EmptyState
      v-else-if="!loading"
      icon="help"
      title="今天还没有一问"
      text="管理员还没出今天的题，明天再来看看"
      cta-text="去写笔记"
      @cta="router.push('/zhiyu/edit')"
    />

    <section v-if="feedback" class="fb-section">
      <h2 class="sec-title"><AppIcon name="check" /> {{ feedback.fresh ? '已提交' : '你的回答' }}</h2>
      <p class="fb-mine">{{ feedback.myContent }}</p>
      <div v-if="feedback.reference" class="fb-ref">
        <span class="fb-label">参考答案</span>
        <p>{{ feedback.reference }}</p>
      </div>
      <div v-else class="fb-ref fb-ref-none">
        <span class="fb-label">参考答案</span>
        <p>暂无官方参考答案</p>
        <p v-if="feedback.top" class="fb-top">
          <span class="fb-label">最受认可的回答 · {{ feedback.top.nickname || feedback.top.username }}</span>
          {{ feedback.top.content }}
        </p>
      </div>
      <p class="fb-note">这是一道开放题，没有标准对错，看看大家的回答吧。</p>
    </section>

    <section v-if="question" class="a-section">
      <h2 class="sec-title">全部回答 <span class="sec-count">{{ question.answers?.length || 0 }}</span></h2>
      <div v-if="!question.answers?.length" class="empty">还没有人回答，来当第一个</div>
      <div v-else class="a-list">
        <article v-for="(a, i) in question.answers" :key="a.id" class="a-item">
          <span class="a-rank">{{ i + 1 }}</span>
          <div class="a-ava" @click="goUser(a)">
            <img v-if="a.avatar" :src="a.avatar" alt="" @error="a.avatar = ''" />
            <span v-else>{{ (a.nickname || a.username || '?').slice(0, 1) }}</span>
          </div>
          <div class="a-body">
            <div class="a-name" @click="goUser(a)">{{ a.nickname || a.username }} <span v-if="a.user_id === auth.user?.id" class="a-mine">我的回答</span></div>
            <p class="a-text">{{ a.content }}</p>
            <div class="a-foot">
              <span class="a-time">{{ timeAgo(a.created_at) }}</span>
              <button class="a-like" :class="{ on: liked[a.id] }" type="button" @click="toggleLike(a)">
                <AppIcon name="like" /> {{ a.likes_count || 0 }}
              </button>
              <button class="a-reply-btn" type="button" @click="toggleReplies(a)">
                <AppIcon name="chat" /> 回复（{{ a.reply_count || 0 }}）
              </button>
            </div>
            <div v-if="replyOpen[a.id]" class="a-replies">
              <div v-for="r in replies[a.id] || []" :key="r.id" class="a-reply">
                <span class="a-reply-name">{{ r.nickname || r.username }}</span>
                <p class="a-reply-text">{{ r.content }}</p>
                <div class="a-reply-foot">
                  <span class="a-time">{{ timeAgo(r.created_at) }}</span>
                  <button v-if="canDelReply(r)" class="a-reply-del" type="button" @click="delReply(a, r)">删除</button>
                </div>
              </div>
              <div v-if="!(replies[a.id] || []).length" class="a-reply-empty">暂无回复</div>
              <div v-if="auth.isLogin" class="a-reply-compose">
                <input v-model="replyDraft[a.id]" maxlength="1000" placeholder="写下你的回复…" @keyup.enter="sendReply(a)" />
                <button type="button" :disabled="!replyDraft[a.id]?.trim() || replySending[a.id]" @click="sendReply(a)">回复</button>
              </div>
              <div v-else class="a-reply-login">登录后可回复</div>
            </div>
          </div>
        </article>
      </div>
    </section>

    <section v-if="history.length" class="h-section">
      <h2 class="sec-title">往期一问</h2>
      <div class="h-list">
        <button
          v-for="h in visibleHistory" :key="h.id" type="button" class="h-item"
          @click="openHistory(h)"
        >
          <span class="h-date">{{ formatDate(h.qdate) }}</span>
          <span class="h-title">{{ h.title }}</span>
          <span v-if="answeredDates.has(h.qdate)" class="h-done">已答</span>
          <span class="h-cnt">{{ h.answer_count || 0 }} 答</span>
          <span class="h-go">›</span>
        </button>
      </div>
    </section>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { ElMessage } from 'element-plus'
import api from '@/utils/api.js'
import { useAuthStore } from '@/stores/auth.js'
import AppIcon from '@/design/AppIcon.vue'
import EmptyState from '@/components/EmptyState.vue'

const router = useRouter()
const route = useRoute()
const auth = useAuthStore()
const question = ref(null)
const history = ref([])
const draft = ref('')
const sending = ref(false)
const liked = ref({})
const loading = ref(true)
const streak = ref(null)
const viewingPast = ref(false)
const feedback = ref(null)
// 回答的回复（P2-29）：按回答 id 存列表/展开态/草稿
const replies = ref({})
const replyOpen = ref({})
const replyDraft = ref({})
const replySending = ref({})

const myAnswers = computed(() => {
  if (!question.value) return []
  if (question.value.my_answers?.length) return question.value.my_answers
  if (!auth.isLogin || !auth.user?.id) return []
  return (question.value.answers || []).filter((a) => a.user_id === auth.user.id)
})
const answeredDates = computed(() => new Set(streak.value?.answered_dates || []))
const visibleHistory = computed(() => (history.value || []).filter((x) => x.id !== question.value?.id))

const canSubmit = computed(() => draft.value.trim().length >= 2)
const formatDate = (s) => (s || '').replace(/-/g, '.')
const todayLabel = computed(() => {
  const d = new Date()
  return `${d.getFullYear()}.${String(d.getMonth() + 1).padStart(2, '0')}.${String(d.getDate()).padStart(2, '0')}`
})

function timeAgo(s) {
  if (!s) return ''
  const t = new Date(String(s).replace(' ', 'T'))
  const d = (Date.now() - t.getTime()) / 1000
  if (d < 60) return '刚刚'
  if (d < 3600) return Math.floor(d / 60) + ' 分钟前'
  if (d < 86400) return Math.floor(d / 3600) + ' 小时前'
  return Math.floor(d / 86400) + ' 天前'
}

function goUser(a) {
  const k = a.public_id || a.user_id
  if (k) router.push('/zhiyu/user/' + k)
}

function applyFeedback(fresh = false, myContent = '') {
  const q = question.value
  if (!q) { feedback.value = null; return }
  const mine = myAnswers.value
  if (!mine.length && !fresh) { feedback.value = null; return }
  const content = fresh ? myContent : mine[mine.length - 1].content
  const top = (q.answers || []).find((a) => a.user_id !== auth.user?.id) || null
  feedback.value = { fresh, myContent: content, reference: q.reference_answer || '', top }
}

async function load() {
  loading.value = true
  try {
    const r = await api.get('/daily/today')
    question.value = r.data.question
    const h = await api.get('/daily/history')
    history.value = h.data.items || []
    viewingPast.value = false
    applyFeedback()
    // 分享直达：/zhiyu/daily?q=<题目 id> 打开指定一问
    const qid = route.query.q
    if (qid) {
      try {
        const d = await api.get(`/daily/${qid}`)
        question.value = d.data.question
        viewingPast.value = true
        applyFeedback()
      } catch (e) { /* 题目不存在就回落今日一问 */ }
    }
  } catch (e) { /* 忽略 */ } finally {
    loading.value = false
  }
  if (auth.isLogin) {
    try { streak.value = (await api.get('/daily/streak')).data } catch (e) { /* 忽略 */ }
  }
}

// ── 分享（P2-29）：系统分享优先，否则复制链接 ──
async function shareQuestion() {
  const q = question.value
  if (!q) return
  const url = `${window.location.origin}/zhiyu/daily?q=${q.id}`
  const text = `每日一问：${q.title}`
  try {
    if (navigator.share) { await navigator.share({ title: '知屿·每日一问', text, url }); return }
  } catch (e) { if (e?.name === 'AbortError') return }
  try { await navigator.clipboard.writeText(url); ElMessage.success('链接已复制') }
  catch (e) { ElMessage.error('复制失败，请手动复制地址栏链接') }
}

// ── 回答的回复（P2-29） ──
async function toggleReplies(a) {
  replyOpen.value = { ...replyOpen.value, [a.id]: !replyOpen.value[a.id] }
  if (replyOpen.value[a.id] && !replies.value[a.id]) {
    try {
      const r = await api.get(`/daily/answers/${a.id}/replies`)
      replies.value = { ...replies.value, [a.id]: r.data.items || [] }
    } catch (e) { /* 忽略 */ }
  }
}
async function sendReply(a) {
  const content = (replyDraft.value[a.id] || '').trim()
  if (!content || replySending.value[a.id]) return
  replySending.value = { ...replySending.value, [a.id]: true }
  try {
    await api.post(`/daily/answers/${a.id}/replies`, { content })
    const r = await api.get(`/daily/answers/${a.id}/replies`)
    replies.value = { ...replies.value, [a.id]: r.data.items || [] }
    a.reply_count = (replies.value[a.id] || []).length
    replyDraft.value = { ...replyDraft.value, [a.id]: '' }
  } catch (e) { ElMessage.error(e.response?.data?.error || '回复失败') }
  finally { replySending.value = { ...replySending.value, [a.id]: false } }
}
async function delReply(a, r) {
  try {
    await api.delete(`/daily/replies/${r.id}`)
    replies.value = { ...replies.value, [a.id]: (replies.value[a.id] || []).filter((x) => x.id !== r.id) }
    a.reply_count = Math.max(0, (a.reply_count || 0) - 1)
  } catch (e) { ElMessage.error(e.response?.data?.error || '删除失败') }
}
const canDelReply = (r) => auth.isLogin && (r.user_id === auth.user?.id || ['admin', 'moderator'].includes(auth.user?.role))

async function openHistory(h) {
  try {
    const r = await api.get(`/daily/${h.id}`)
    question.value = r.data.question
    viewingPast.value = true
    draft.value = ''
    applyFeedback()
    window.scrollTo({ top: 0, behavior: 'smooth' })
  } catch (e) {
    ElMessage.error('打开失败')
  }
}

async function backToToday() {
  await load()
  window.scrollTo({ top: 0, behavior: 'smooth' })
}

async function submit() {
  if (!canSubmit.value || !question.value) return
  sending.value = true
  try {
    const content = draft.value.trim()
    await api.post('/daily/answer', { question_id: question.value.id, content })
    ElMessage.success('已回答 +2 知屿币')
    draft.value = ''
    const r = await api.get(`/daily/${question.value.id}`)
    question.value = r.data.question
    applyFeedback(true, content)
    if (auth.isLogin) {
      try { streak.value = (await api.get('/daily/streak')).data } catch (e) { /* 忽略 */ }
    }
  } catch (e) {
    ElMessage.error(e.response?.data?.error || '提交失败')
  } finally {
    sending.value = false
  }
}

async function toggleLike(a) {
  if (!auth.isLogin) { router.push('/login'); return }
  try {
    const r = await api.post(`/daily/answers/${a.id}/like`)
    liked.value = { ...liked.value, [a.id]: !!r.data.liked }
    a.likes_count = (a.likes_count || 0) + (r.data.liked ? 1 : -1)
  } catch (e) { /* 忽略 */ }
}

onMounted(load)
</script>

<style scoped>
/* 暖纸单栏：一张纸卡 + 细线分隔，标题衬线，无渐变、无卡片墙 */
.dq-page { max-width: var(--content-narrow); margin: 0 auto; padding: var(--page-pad-top) 20px 90px; }

.dq-head {
  display: flex; align-items: baseline; justify-content: space-between;
  padding-bottom: 14px; margin-bottom: 26px;
  border-bottom: 1px solid var(--hairline, var(--border));
}
.dq-kicker {
  font-family: var(--font-display);
  font-size: var(--fs-base); font-weight: 700; letter-spacing: 4px;
  color: var(--brand-1);
}
.dq-date { font-size: 12.5px; color: var(--text2); font-variant-numeric: tabular-nums; }
.dq-head-right { display: flex; align-items: center; gap: var(--sp-3); }
.dq-streak {
  display: inline-flex; align-items: center; gap: var(--sp-1);
  font-size: 12.5px; font-weight: 700; color: var(--brand-1);
  background: var(--bg-soft); border: 1px solid var(--border);
  border-radius: 999px; padding: var(--sp-1) 10px; white-space: nowrap;
}
.dq-streak .app-ic { width: 14px; height: 14px; }
.dq-streak-total { font-weight: 400; color: var(--text2); }

.dq-back {
  display: inline-flex; align-items: center; gap: 2px;
  border: none; background: none; cursor: pointer;
  color: var(--brand-1); font-size: var(--fs-md); font-weight: 700;
  padding: 0; margin: -8px 0 18px;
}

.q-mine {
  margin: 0 0 20px; padding: var(--sp-3) 14px;
  border: 1px solid var(--border); border-left: 3px solid var(--brand-1);
  border-radius: 10px; background: var(--bg-soft);
}
.q-mine-tag { display: block; font-size: 11.5px; font-weight: 700; color: var(--brand-1); margin-bottom: 6px; }
.q-mine-text { margin: 0 0 6px; font-size: 13.5px; line-height: 1.7; color: var(--text1); white-space: pre-wrap; word-break: break-word; }
.q-mine-text:last-child { margin-bottom: 0; }

.fb-section {
  margin: 0 0 var(--sp-8); padding: var(--sp-4);
  border: 1px solid var(--border); border-radius: var(--r-md);
  background: var(--card-bg);
}
.fb-section .sec-title { display: flex; align-items: center; gap: 6px; margin-bottom: 10px; }
.fb-section .sec-title .app-ic { width: 16px; height: 16px; color: var(--brand-1); }
.fb-mine { margin: 0 0 14px; font-size: 14px; line-height: 1.7; color: var(--text1); white-space: pre-wrap; word-break: break-word; }
.fb-ref { border-top: 1px solid var(--hairline, var(--border)); padding-top: var(--sp-3); }
.fb-ref p { margin: 0 0 var(--sp-2); font-size: 14px; line-height: 1.7; color: var(--text1); white-space: pre-wrap; word-break: break-word; }
.fb-label { display: block; font-size: 11.5px; font-weight: 700; color: var(--brand-1); margin-bottom: 6px; }
.fb-ref-none > p:first-of-type { color: var(--text2); }
.fb-top { border-top: 1px dashed var(--border); padding-top: 10px; margin-top: 10px; }
.fb-note { margin: var(--sp-3) 0 0; font-size: var(--fs-sm); color: var(--text2); line-height: 1.6; }

.a-mine {
  font-size: 10.5px; font-weight: 700; color: var(--brand-1);
  background: var(--bg-soft); border: 1px solid var(--border);
  border-radius: 999px; padding: 1px 7px; margin-left: var(--sp-1); vertical-align: 1px;
}

.q-block { margin-bottom: 36px; }
.q-title {
  margin: 0 0 14px;
  font-family: var(--font-display);
  font-size: var(--title-lg); line-height: 1.45; font-weight: 700;
  color: var(--text1);
}
.q-body { margin: 0 0 var(--sp-4); color: var(--text2); font-size: 14.5px; line-height: 1.8; }
.q-meta { margin: 0 0 20px; font-size: 12.5px; color: var(--text2); }

.q-compose {
  border: 1px solid var(--border);
  border-radius: var(--r-md);
  background: var(--card-bg);
  padding: var(--sp-3) 14px 10px;
}
.q-compose textarea {
  width: 100%; box-sizing: border-box; border: none; outline: none; resize: vertical;
  background: transparent; color: var(--text1); font-size: 14px; font-family: inherit;
  line-height: 1.7; min-height: 72px;
}
.q-compose textarea::placeholder { color: var(--text2); }
.q-compose-foot { display: flex; align-items: center; justify-content: space-between; margin-top: var(--sp-2); }
.cnt { font-size: var(--fs-xs); color: var(--text2); font-variant-numeric: tabular-nums; }
.q-submit {
  border: none; border-radius: 999px; padding: var(--sp-2) 20px;
  font-size: var(--fs-md); font-weight: 700; cursor: pointer;
  color: var(--btn-text-contrast, #fff);
  background: var(--brand-1);
}
.q-submit:hover { background: var(--brand-2); }
.q-submit:disabled { opacity: .45; cursor: not-allowed; }

.q-login {
  display: flex; align-items: center; justify-content: space-between;
  padding: 14px var(--sp-4); border-radius: var(--r-md);
  background: var(--bg-soft); border: 1px solid var(--border);
  font-size: var(--fs-md); color: var(--text2);
}
.q-login button {
  border: none; border-radius: 999px; padding: 7px var(--sp-4);
  font-size: 12.5px; font-weight: 700; cursor: pointer;
  color: var(--btn-text-contrast, #fff);
  background: var(--brand-1);
}

.sec-title {
  margin: 0 0 var(--sp-1);
  font-family: var(--font-display);
  font-size: var(--fs-lg); font-weight: 700; color: var(--text1);
}
.sec-count { font-size: var(--fs-sm); color: var(--text2); font-family: inherit; font-weight: 400; margin-left: 2px; }

.a-section { margin-top: var(--sp-2); }
.a-list { display: flex; flex-direction: column; }
.a-item {
  display: flex; gap: var(--sp-3);
  padding: 18px 2px;
  border-bottom: 1px solid var(--hairline, var(--border));
}
.a-item:last-child { border-bottom: none; }
.a-rank {
  flex-shrink: 0; width: 20px; padding-top: 3px;
  font-family: var(--font-display);
  font-size: var(--fs-md); color: var(--text2); text-align: right;
  font-variant-numeric: tabular-nums;
}
.a-ava {
  width: 34px; height: 34px; border-radius: 50%; overflow: hidden; flex-shrink: 0;
  background: var(--bg-soft); display: flex; align-items: center; justify-content: center;
  font-weight: 700; color: var(--text1); cursor: pointer; font-size: var(--fs-md);
  border: 1px solid var(--border);
}
.a-ava img { width: 100%; height: 100%; object-fit: cover; }
.a-body { flex: 1; min-width: 0; }
.a-name { font-size: var(--fs-md); font-weight: 700; cursor: pointer; margin-bottom: var(--sp-1); color: var(--text1); }
.a-text { margin: 0 0 var(--sp-2); font-size: 14px; line-height: 1.7; white-space: pre-wrap; word-break: break-word; color: var(--text1); }
.a-foot { display: flex; align-items: center; gap: 14px; }
.a-time { font-size: 11.5px; color: var(--text2); }
.a-like {
  border: none; background: none; color: var(--text2);
  padding: 0; font-size: var(--fs-sm); cursor: pointer;
  display: inline-flex; align-items: center; gap: var(--sp-1);
}
.a-like .app-ic { width: 14px; height: 14px; }
.a-like:hover { color: var(--brand-1); }
.a-like.on { color: var(--brand-1); }

/* 分享 + 回答回复（P2-29） */
.q-actions { display: flex; gap: var(--sp-2); margin: -8px 0 20px; }
.q-share {
  display: inline-flex; align-items: center; gap: 5px;
  border: 1px solid var(--border); border-radius: 999px; padding: 6px 14px;
  background: var(--card-bg); color: var(--brand-1); font-size: 12.5px; font-weight: 700;
  cursor: pointer; font-family: inherit;
}
.q-share:hover { border-color: var(--brand-1); }
.q-share .app-ic { width: 14px; height: 14px; }
.a-reply-btn {
  border: none; background: none; color: var(--text2);
  padding: 0; font-size: var(--fs-sm); cursor: pointer;
  display: inline-flex; align-items: center; gap: var(--sp-1);
}
.a-reply-btn .app-ic { width: 14px; height: 14px; }
.a-reply-btn:hover { color: var(--brand-1); }
.a-replies {
  margin-top: var(--sp-3); padding: var(--sp-3) var(--sp-3) 10px;
  border-radius: 10px; background: var(--bg-soft);
  border: 1px solid var(--hairline, var(--border));
}
.a-reply { padding: var(--sp-2) 0; border-bottom: 1px dashed var(--border); }
.a-reply:last-of-type { border-bottom: none; }
.a-reply-name { font-size: 12.5px; font-weight: 700; color: var(--text1); }
.a-reply-text { margin: 3px 0 6px; font-size: 13.5px; line-height: 1.7; white-space: pre-wrap; word-break: break-word; color: var(--text1); }
.a-reply-foot { display: flex; align-items: center; gap: var(--sp-3); }
.a-reply-del { border: none; background: none; color: var(--text2); font-size: 11.5px; cursor: pointer; padding: 0; }
.a-reply-del:hover { color: #dc2626; }
.a-reply-empty { font-size: 12.5px; color: var(--text2); padding: var(--sp-1) 0 var(--sp-2); }
.a-reply-login { font-size: 12.5px; color: var(--text2); padding-top: var(--sp-2); }
.a-reply-compose { display: flex; gap: var(--sp-2); margin-top: 10px; }
.a-reply-compose input {
  flex: 1; min-width: 0; box-sizing: border-box;
  border: 1px solid var(--border); border-radius: 999px; padding: var(--sp-2) 14px;
  background: var(--card-bg); color: var(--text1); font-size: var(--fs-md); font-family: inherit; outline: none;
}
.a-reply-compose input:focus { border-color: var(--brand-1); }
.a-reply-compose button {
  flex-shrink: 0; border: none; border-radius: 999px; padding: var(--sp-2) var(--sp-4);
  font-size: 12.5px; font-weight: 700; cursor: pointer;
  color: var(--btn-text-contrast, #fff); background: var(--brand-1);
}
.a-reply-compose button:disabled { opacity: .45; cursor: not-allowed; }

.empty { text-align: center; color: var(--text2); padding: 28px 10px; font-size: var(--fs-md); }
.empty.big { padding: 60px 20px; }

.h-section { margin-top: 36px; }
.h-list { display: flex; flex-direction: column; }
.h-item {
  display: flex; align-items: center; gap: var(--sp-3); width: 100%;
  padding: 13px 2px; text-align: left; cursor: pointer;
  border: none; border-bottom: 1px solid var(--hairline, var(--border));
  background: none; font-family: inherit;
}
.h-item:last-child { border-bottom: none; }
.h-item:hover .h-title { color: var(--brand-1); }
.h-date { flex-shrink: 0; font-size: var(--fs-sm); color: var(--text2); font-variant-numeric: tabular-nums; width: 64px; }
.h-title { flex: 1; min-width: 0; font-size: 13.5px; color: var(--text1); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.h-done {
  flex-shrink: 0; font-size: 10.5px; font-weight: 700; color: var(--brand-1);
  background: var(--bg-soft); border: 1px solid var(--border);
  border-radius: 999px; padding: 1px 7px;
}
.h-cnt { flex-shrink: 0; font-size: var(--fs-sm); color: var(--text2); }
.h-go { flex-shrink: 0; font-size: var(--fs-lg); color: var(--text2); line-height: 1; }

@media (max-width: 720px) {
  .dq-page { padding: var(--page-pad-top) 16px 76px; }
  .q-title { font-size: var(--title-md); }
  .a-rank { display: none; }
  .dq-streak-total { display: none; }
  .dq-head { flex-wrap: wrap; gap: var(--sp-2); }
}
</style>
