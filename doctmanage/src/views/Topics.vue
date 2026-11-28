<!-- 知屿话题：轻帖讨论，不是笔记 -->
<template>
  <div class="tp-page">
    <header class="tp-hero">
      <div>
        <p class="kicker">TOPICS</p>
        <h1 class="title">知屿<span class="grad">话题</span></h1>
        <p class="desc">轻量讨论：提问、吐槽、分享方法。不是正式笔记。</p>
      </div>
      <button v-if="!composeOpen" class="post-btn" type="button" @click="openCompose">＋ 发话题</button>
    </header>

    <div v-if="composeOpen" class="compose">
      <input v-model="form.title" maxlength="80" placeholder="一句话标题" class="c-title" />
      <textarea v-model="form.content" rows="3" maxlength="1000" placeholder="补充说明（可选）"></textarea>
      <div class="compose-foot">
        <input v-model="form.tag" maxlength="16" class="tag-input" placeholder="# 标签，如 408" />
        <div class="compose-acts">
          <button type="button" class="ghost" @click="composeOpen = false">收起</button>
          <button type="button" class="primary" :disabled="!form.title.trim() || sending" @click="submitPost">
            {{ sending ? '发布中…' : '发布' }}
          </button>
        </div>
      </div>
    </div>

    <div class="tag-rail">
      <button class="tag-chip" :class="{ on: !tag }" type="button" @click="setTag('')">全部</button>
      <button v-for="t in tags" :key="t" class="tag-chip" :class="{ on: tag === t }" type="button" @click="setTag(t)">#{{ t }}</button>
    </div>

    <div v-if="loading" class="empty">加载中…</div>
    <div v-else-if="!items.length" class="empty big">
      <p>还没有话题</p>
      <button v-if="auth.isLogin" type="button" class="post-btn" @click="openCompose">发第一条</button>
    </div>

    <div v-else class="feed">
      <article v-for="p in items" :key="p.id" class="post">
        <div class="post-head">
          <div class="ava" @click="goUser(p)">
            <img v-if="p.avatar" :src="p.avatar" alt="" />
            <span v-else>{{ (p.nickname || p.username || '?').slice(0, 1) }}</span>
          </div>
          <div class="head-meta">
            <div class="name" @click="goUser(p)">{{ p.nickname || p.username }}</div>
            <div class="time">{{ timeAgo(p.created_at) }}</div>
          </div>
          <span v-if="p.tag" class="tag">#{{ p.tag }}</span>
        </div>

        <h3 class="post-title" @click="toggleDetail(p)">{{ p.title }}</h3>
        <p v-if="p.content" class="post-content" :class="{ open: detailId === p.id }" @click="toggleDetail(p)">{{ p.content }}</p>

        <div class="post-acts">
          <button type="button" @click="toggleDetail(p)"><AppIcon name="chat" /> {{ p.comments_count || 0 }}</button>
          <button type="button" :class="{ on: liked[p.id] }" @click="toggleLike(p)"><AppIcon name="like" /> {{ p.likes_count || 0 }}</button>
        </div>

        <div v-if="detailId === p.id" class="detail-box">
          <div v-if="detailLoading" class="c-empty">加载评论…</div>
          <template v-else>
            <div v-if="!detail?.comments?.length" class="c-empty">还没有评论</div>
            <div v-for="c in detail?.comments" :key="c.id" class="c-item">
              <b>{{ c.nickname || c.username }}</b>
              <span>{{ c.content }}</span>
            </div>
          </template>
          <div class="c-bar">
            <input v-model="commentDraft" placeholder="写评论…" @keyup.enter="submitComment" />
            <button type="button" :disabled="!commentDraft.trim()" @click="submitComment">发送</button>
          </div>
        </div>
      </article>
    </div>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import api from '@/utils/api.js'
import { useAuthStore } from '@/stores/auth.js'
import AppIcon from '@/design/AppIcon.vue'

const router = useRouter()
const auth = useAuthStore()
const items = ref([])
const tags = ref([])
const tag = ref('')
const loading = ref(true)
const composeOpen = ref(false)
const sending = ref(false)
const form = ref({ title: '', content: '', tag: '' })
const liked = ref({})
const detailId = ref(null)
const detail = ref(null)
const detailLoading = ref(false)
const commentDraft = ref('')

function setTag(t) {
  tag.value = t
  load()
}

function openCompose() {
  if (!auth.isLogin) { router.push('/login'); return }
  composeOpen.value = true
}

function goUser(p) {
  const k = p.public_id || p.user_id
  if (k) router.push('/zhiyu/user/' + k)
}

function toggleDetail(p) {
  if (detailId.value === p.id) {
    detailId.value = null
    detail.value = null
    return
  }
  detailId.value = p.id
  detail.value = null
  detailLoading.value = true
  loadDetail(p.id)
}

async function loadDetail(id) {
  try {
    const r = await api.get(`/topics/${id}`)
    detail.value = r.data.post
  } catch (e) { /* 忽略 */ } finally {
    detailLoading.value = false
  }
}

async function submitComment() {
  if (!auth.isLogin) { router.push('/login'); return }
  if (!commentDraft.value.trim() || !detail.value) return
  try {
    await api.post(`/topics/${detail.value.id}/comments`, { content: commentDraft.value.trim() })
    commentDraft.value = ''
    await loadDetail(detail.value.id)
    await load()
  } catch (e) {
    ElMessage.error(e.response?.data?.error || '评论失败')
  }
}

function timeAgo(s) {
  if (!s) return ''
  const t = new Date(String(s).replace(' ', 'T'))
  const d = (Date.now() - t.getTime()) / 1000
  if (d < 60) return '刚刚'
  if (d < 3600) return Math.floor(d / 60) + ' 分钟前'
  if (d < 86400) return Math.floor(d / 3600) + ' 小时前'
  return Math.floor(d / 86400) + ' 天前'
}

async function load() {
  loading.value = true
  try {
    const r = await api.get('/topics', { params: { tag: tag.value || undefined } })
    items.value = r.data.items || []
    tags.value = r.data.tags || []
  } catch (e) { /* 忽略 */ } finally {
    loading.value = false
  }
}

async function submitPost() {
  sending.value = true
  try {
    await api.post('/topics', form.value)
    ElMessage.success('已发布')
    composeOpen.value = false
    form.value = { title: '', content: '', tag: '' }
    await load()
  } catch (e) {
    ElMessage.error(e.response?.data?.error || '发布失败')
  } finally {
    sending.value = false
  }
}

async function toggleLike(p) {
  if (!auth.isLogin) { router.push('/login'); return }
  try {
    const r = await api.post(`/topics/${p.id}/like`)
    liked.value = { ...liked.value, [p.id]: !!r.data.liked }
    p.likes_count = (p.likes_count || 0) + (r.data.liked ? 1 : -1)
  } catch (e) { /* 忽略 */ }
}

onMounted(load)
</script>

<style scoped>
.tp-page { max-width: 720px; margin: 0 auto; padding: 88px 20px 90px; }

.tp-hero {
  display: flex; align-items: flex-end; justify-content: space-between;
  gap: 12px; margin-bottom: 18px;
}
.kicker { font-size: 11px; letter-spacing: 2px; color: var(--text2); margin: 0 0 6px; }
.title { font-size: 28px; font-weight: 800; margin: 0 0 6px; }
.grad {
  background: linear-gradient(120deg, var(--brand-1), var(--brand-2));
  -webkit-background-clip: text; background-clip: text; color: transparent;
}
.desc { color: var(--text2); font-size: 13.5px; margin: 0; }

.post-btn {
  flex-shrink: 0; border: none; border-radius: 999px; padding: 10px 18px;
  font-size: 13px; font-weight: 700; cursor: pointer; color: #fff;
  background: linear-gradient(120deg, var(--brand-1), var(--brand-2));
  box-shadow: 0 8px 20px color-mix(in srgb, var(--brand-1) 25%, transparent);
}

.compose {
  border-radius: 16px; border: 1px solid color-mix(in srgb, var(--brand-1) 30%, var(--border));
  background: var(--card-bg); padding: 14px; margin-bottom: 14px;
  display: flex; flex-direction: column; gap: 8px;
  box-shadow: 0 10px 28px color-mix(in srgb, var(--brand-1) 8%, transparent);
}
.compose input, .compose textarea {
  width: 100%; box-sizing: border-box;
  border-radius: 10px; border: 1px solid var(--border);
  background: var(--bg); color: var(--text1);
  padding: 11px 12px; font-size: 14px; font-family: inherit;
}
.compose .c-title { font-weight: 600; }
.compose-foot { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.compose-foot .tag-input { flex: 1; min-width: 120px; font-size: 13px; }
.compose-acts { display: flex; gap: 8px; }
.compose-acts button {
  border-radius: 999px; padding: 8px 16px; font-size: 13px; cursor: pointer;
  border: 1px solid var(--border); background: transparent; color: var(--text1);
}
.compose-acts button.primary {
  border: none; color: #fff; font-weight: 700;
  background: linear-gradient(120deg, var(--brand-1), var(--brand-2));
}
.compose-acts button.primary:disabled { opacity: .5; }

.tag-rail {
  display: flex; gap: 8px; overflow-x: auto; scrollbar-width: none;
  margin-bottom: 14px; padding-bottom: 2px;
}
.tag-rail::-webkit-scrollbar { display: none; }
.tag-chip {
  flex: 0 0 auto; padding: 6px 12px; border-radius: 999px;
  border: 1px solid rgba(148,163,184,.35); background: rgba(255,255,255,.55);
  color: #475569; font-size: 12.5px; cursor: pointer;
}
.tag-chip.on {
  color: var(--brand-1);
  border-color: color-mix(in srgb, var(--brand-1) 40%, transparent);
  background: color-mix(in srgb, var(--brand-1) 8%, #fff);
}

.feed { display: flex; flex-direction: column; gap: 10px; }
.post {
  border-radius: 16px; border: 1px solid var(--border);
  background: var(--card-bg); padding: 16px 16px 12px;
  transition: border-color .15s;
}
.post:hover { border-color: color-mix(in srgb, var(--brand-1) 25%, var(--border)); }
.post-head { display: flex; align-items: center; gap: 10px; margin-bottom: 10px; }
.ava {
  width: 34px; height: 34px; border-radius: 50%; overflow: hidden;
  background: var(--bg-soft); display: flex; align-items: center; justify-content: center;
  font-weight: 700; font-size: 13px; cursor: pointer; flex-shrink: 0;
}
.ava img { width: 100%; height: 100%; object-fit: cover; }
.head-meta { flex: 1; min-width: 0; }
.name { font-size: 13px; font-weight: 700; cursor: pointer; }
.time { font-size: 11.5px; color: var(--text2); }
.tag {
  flex-shrink: 0; font-size: 11.5px; color: var(--brand-1);
  background: color-mix(in srgb, var(--brand-1) 10%, transparent);
  padding: 3px 8px; border-radius: 999px;
}
.post-title { margin: 0 0 6px; font-size: 16px; line-height: 1.4; cursor: pointer; }
.post-content {
  margin: 0 0 10px; font-size: 13.5px; color: var(--text2); line-height: 1.65;
  display: -webkit-box; -webkit-line-clamp: 3; line-clamp: 3; -webkit-box-orient: vertical; overflow: hidden;
  cursor: pointer;
}
.post-content.open {
  display: block; -webkit-line-clamp: unset; line-clamp: unset; overflow: visible;
}
.post-acts { display: flex; gap: 16px; }
.post-acts button {
  border: none; background: none; color: var(--text2); font-size: 12.5px; cursor: pointer; padding: 0;
  display: inline-flex; align-items: center; gap: 4px;
}
.post-acts button .app-ic { width: 14px; height: 14px; }
.post-acts button.on { color: var(--brand-1); }

.detail-box {
  margin-top: 12px; padding-top: 12px; border-top: 1px solid var(--border);
}
.c-item { font-size: 13px; margin-bottom: 8px; line-height: 1.55; }
.c-item b { margin-right: 6px; color: var(--text1); }
.c-item span { color: var(--text2); }
.c-empty { font-size: 12.5px; color: var(--text2); padding: 6px 0 10px; }
.c-bar { display: flex; gap: 8px; margin-top: 8px; }
.c-bar input {
  flex: 1; min-width: 0; border-radius: 999px; border: 1px solid var(--border);
  background: var(--bg); color: var(--text1); padding: 8px 14px; font-size: 13px;
}
.c-bar button {
  border: none; border-radius: 999px; padding: 8px 14px; font-size: 13px; cursor: pointer;
  color: #fff; font-weight: 600; background: linear-gradient(120deg, var(--brand-1), var(--brand-2));
}
.c-bar button:disabled { opacity: .45; }

.empty { text-align: center; color: var(--text2); padding: 40px 10px; font-size: 13px; }
.empty.big { padding: 56px 16px; display: flex; flex-direction: column; align-items: center; gap: 12px; }

@media (max-width: 720px) {
  .tp-page { padding: 100px 14px 76px; }
  .title { font-size: 22px; }
  .tp-hero { flex-direction: column; align-items: stretch; }
  .post-btn { width: 100%; }
}
</style>
