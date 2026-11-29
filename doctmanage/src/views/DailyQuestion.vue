<!-- 每日一问：一张安静的纸卡 + 回答区 + 往期 -->
<template>
  <div class="dq-page">
    <header class="dq-head">
      <span class="dq-kicker">每日一问</span>
      <span class="dq-date">{{ formatDate(question?.qdate) || todayLabel }}</span>
    </header>

    <section v-if="question" class="q-block">
      <h1 class="q-title">{{ question.title }}</h1>
      <p v-if="question.body" class="q-body">{{ question.body }}</p>
      <p class="q-meta">{{ question.answer_count || 0 }} 人已答 · 每人最多 3 条 · 回答 +2 知屿币</p>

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
    <div v-else-if="!loading" class="empty big">今天还没有一问，稍后再来</div>

    <section v-if="question" class="a-section">
      <h2 class="sec-title">全部回答 <span class="sec-count">{{ question.answers?.length || 0 }}</span></h2>
      <div v-if="!question.answers?.length" class="empty">还没有人回答，来当第一个</div>
      <div v-else class="a-list">
        <article v-for="(a, i) in question.answers" :key="a.id" class="a-item">
          <span class="a-rank">{{ i + 1 }}</span>
          <div class="a-ava" @click="goUser(a)">
            <img v-if="a.avatar" :src="a.avatar" alt="" />
            <span v-else>{{ (a.nickname || a.username || '?').slice(0, 1) }}</span>
          </div>
          <div class="a-body">
            <div class="a-name" @click="goUser(a)">{{ a.nickname || a.username }}</div>
            <p class="a-text">{{ a.content }}</p>
            <div class="a-foot">
              <span class="a-time">{{ timeAgo(a.created_at) }}</span>
              <button class="a-like" :class="{ on: liked[a.id] }" type="button" @click="toggleLike(a)">
                <AppIcon name="like" /> {{ a.likes_count || 0 }}
              </button>
            </div>
          </div>
        </article>
      </div>
    </section>

    <section v-if="history.length" class="h-section">
      <h2 class="sec-title">往期一问</h2>
      <div class="h-list">
        <div v-for="h in history" :key="h.id" class="h-item">
          <span class="h-date">{{ formatDate(h.qdate) }}</span>
          <span class="h-title">{{ h.title }}</span>
          <span class="h-cnt">{{ h.answer_count || 0 }} 答</span>
        </div>
      </div>
    </section>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import api from '@/utils/api.js'
import { useAuthStore } from '@/stores/auth.js'
import AppIcon from '@/design/AppIcon.vue'

const router = useRouter()
const auth = useAuthStore()
const question = ref(null)
const history = ref([])
const draft = ref('')
const sending = ref(false)
const liked = ref({})
const loading = ref(true)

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

async function load() {
  loading.value = true
  try {
    const r = await api.get('/daily/today')
    question.value = r.data.question
    const h = await api.get('/daily/history')
    history.value = (h.data.items || []).filter((x) => x.id !== question.value?.id)
  } catch (e) { /* 忽略 */ } finally {
    loading.value = false
  }
}

async function submit() {
  if (!canSubmit.value || !question.value) return
  sending.value = true
  try {
    await api.post('/daily/answer', { question_id: question.value.id, content: draft.value.trim() })
    ElMessage.success('已回答 +2 知屿币')
    draft.value = ''
    await load()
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
.dq-page { max-width: 640px; margin: 0 auto; padding: 88px 20px 90px; }

.dq-head {
  display: flex; align-items: baseline; justify-content: space-between;
  padding-bottom: 14px; margin-bottom: 26px;
  border-bottom: 1px solid var(--hairline, var(--border));
}
.dq-kicker {
  font-family: var(--font-display);
  font-size: 15px; font-weight: 700; letter-spacing: 4px;
  color: var(--brand-1);
}
.dq-date { font-size: 12.5px; color: var(--text2); font-variant-numeric: tabular-nums; }

.q-block { margin-bottom: 36px; }
.q-title {
  margin: 0 0 14px;
  font-family: var(--font-display);
  font-size: 27px; line-height: 1.45; font-weight: 700;
  color: var(--text1);
}
.q-body { margin: 0 0 16px; color: var(--text2); font-size: 14.5px; line-height: 1.8; }
.q-meta { margin: 0 0 20px; font-size: 12.5px; color: var(--text2); }

.q-compose {
  border: 1px solid var(--border);
  border-radius: 12px;
  background: var(--card-bg);
  padding: 12px 14px 10px;
}
.q-compose textarea {
  width: 100%; box-sizing: border-box; border: none; outline: none; resize: vertical;
  background: transparent; color: var(--text1); font-size: 14px; font-family: inherit;
  line-height: 1.7; min-height: 72px;
}
.q-compose textarea::placeholder { color: var(--text2); }
.q-compose-foot { display: flex; align-items: center; justify-content: space-between; margin-top: 8px; }
.cnt { font-size: 11px; color: var(--text2); font-variant-numeric: tabular-nums; }
.q-submit {
  border: none; border-radius: 999px; padding: 8px 20px;
  font-size: 13px; font-weight: 700; cursor: pointer;
  color: var(--btn-text-contrast, #fff);
  background: var(--brand-1);
}
.q-submit:hover { background: var(--brand-2); }
.q-submit:disabled { opacity: .45; cursor: not-allowed; }

.q-login {
  display: flex; align-items: center; justify-content: space-between;
  padding: 14px 16px; border-radius: 12px;
  background: var(--bg-soft); border: 1px solid var(--border);
  font-size: 13px; color: var(--text2);
}
.q-login button {
  border: none; border-radius: 999px; padding: 7px 16px;
  font-size: 12.5px; font-weight: 700; cursor: pointer;
  color: var(--btn-text-contrast, #fff);
  background: var(--brand-1);
}

.sec-title {
  margin: 0 0 4px;
  font-family: var(--font-display);
  font-size: 16px; font-weight: 700; color: var(--text1);
}
.sec-count { font-size: 12px; color: var(--text2); font-family: inherit; font-weight: 400; margin-left: 2px; }

.a-section { margin-top: 8px; }
.a-list { display: flex; flex-direction: column; }
.a-item {
  display: flex; gap: 12px;
  padding: 18px 2px;
  border-bottom: 1px solid var(--hairline, var(--border));
}
.a-item:last-child { border-bottom: none; }
.a-rank {
  flex-shrink: 0; width: 20px; padding-top: 3px;
  font-family: var(--font-display);
  font-size: 13px; color: var(--text2); text-align: right;
  font-variant-numeric: tabular-nums;
}
.a-ava {
  width: 34px; height: 34px; border-radius: 50%; overflow: hidden; flex-shrink: 0;
  background: var(--bg-soft); display: flex; align-items: center; justify-content: center;
  font-weight: 700; color: var(--text1); cursor: pointer; font-size: 13px;
  border: 1px solid var(--border);
}
.a-ava img { width: 100%; height: 100%; object-fit: cover; }
.a-body { flex: 1; min-width: 0; }
.a-name { font-size: 13px; font-weight: 700; cursor: pointer; margin-bottom: 4px; color: var(--text1); }
.a-text { margin: 0 0 8px; font-size: 14px; line-height: 1.7; white-space: pre-wrap; word-break: break-word; color: var(--text1); }
.a-foot { display: flex; align-items: center; gap: 14px; }
.a-time { font-size: 11.5px; color: var(--text2); }
.a-like {
  border: none; background: none; color: var(--text2);
  padding: 0; font-size: 12px; cursor: pointer;
  display: inline-flex; align-items: center; gap: 4px;
}
.a-like .app-ic { width: 14px; height: 14px; }
.a-like:hover { color: var(--brand-1); }
.a-like.on { color: var(--brand-1); }

.empty { text-align: center; color: var(--text2); padding: 28px 10px; font-size: 13px; }
.empty.big { padding: 60px 20px; }

.h-section { margin-top: 36px; }
.h-list { display: flex; flex-direction: column; }
.h-item {
  display: flex; align-items: center; gap: 12px;
  padding: 13px 2px;
  border-bottom: 1px solid var(--hairline, var(--border));
}
.h-item:last-child { border-bottom: none; }
.h-date { flex-shrink: 0; font-size: 12px; color: var(--text2); font-variant-numeric: tabular-nums; width: 64px; }
.h-title { flex: 1; min-width: 0; font-size: 13.5px; color: var(--text1); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.h-cnt { flex-shrink: 0; font-size: 12px; color: var(--text2); }

@media (max-width: 720px) {
  .dq-page { padding: 100px 16px 76px; }
  .q-title { font-size: 22px; }
  .a-rank { display: none; }
}
</style>
