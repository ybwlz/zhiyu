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
      <input v-model="form.title" maxlength="80" aria-label="一句话标题" placeholder="一句话标题" class="c-title" />
      <textarea v-model="form.content" rows="3" maxlength="1000" aria-label="补充说明（可选）" placeholder="补充说明（可选）"></textarea>
      <div class="compose-foot">
        <input v-model="form.tag" maxlength="16" class="tag-input" aria-label="# 标签，如 408" placeholder="# 标签，如 408" />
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

    <!-- P1-14：话题总览（封面 + 排序），只在未选话题时显示 -->
    <div v-if="!tag && topicList.length" class="topics-sec">
      <div class="topics-head">
        <h2 class="topics-title"><AppIcon name="hash" /> 全部话题</h2>
        <div class="sort-seg" role="group" aria-label="话题排序">
          <button type="button" :class="{ on: sortBy === 'heat' }" @click="sortBy = 'heat'"><AppIcon name="flame" /> 按热度</button>
          <button type="button" :class="{ on: sortBy === 'count' }" @click="sortBy = 'count'"><AppIcon name="doc" /> 按帖子数</button>
        </div>
      </div>
      <div class="topic-grid">
        <button v-for="t in topicList" :key="t.tag" type="button" class="topic-card" @click="setTag(t.tag)">
          <span class="tc-cover">
            <img v-if="t.cover" :src="t.cover" alt="" />
            <span v-else class="tc-char">{{ t.tag.slice(0, 1) }}</span>
          </span>
          <span class="tc-body">
            <span class="tc-name">#{{ t.tag }}</span>
            <span class="tc-meta"><span class="tc-num">{{ t.count }} 篇帖子</span><span class="tc-dot">·</span><span class="tc-num">热度 {{ t.heat }}</span></span>
            <span v-if="t.latest" class="tc-latest">最近更新 {{ timeAgo(t.latest) }}</span>
          </span>
        </button>
      </div>
    </div>

    <!-- P1-14：话题页简介（后端无描述字段，展示真实统计并注明暂无简介） -->
    <div v-if="tag && currentTopic" class="topic-intro">
      <button type="button" class="ti-back" @click="setTag('')">‹ 全部话题</button>
      <h2 class="ti-name">#{{ tag }}</h2>
      <p class="ti-desc">暂无简介</p>
      <div class="ti-stats">
        <span class="ti-stat"><AppIcon name="doc" /><b>{{ currentTopic.count }}</b> 篇帖子</span>
        <span class="ti-stat"><AppIcon name="users" /><b>{{ currentTopic.authors }}</b> 人参与</span>
        <span class="ti-stat"><AppIcon name="flame" /><b>{{ currentTopic.heat }}</b> 热度</span>
        <span v-if="currentTopic.latest" class="ti-stat"><AppIcon name="clock" />最近更新 {{ timeAgo(currentTopic.latest) }}</span>
      </div>
    </div>

    <div v-if="loading" class="empty">加载中…</div>
    <EmptyState
      v-else-if="!items.length"
      icon="chat"
      title="还没有话题"
      text="轻量讨论：提问、吐槽、分享方法，来发第一条吧"
      :cta-text="auth.isLogin ? '发第一条' : ''"
      @cta="openCompose"
    />

    <div v-else class="feed">
      <article v-for="p in items" :key="p.id" class="post">
        <div class="post-head">
          <div class="ava" aria-hidden="true" @click="goUser(p)">
            <img v-if="p.avatar" :src="p.avatar" alt="" />
            <span v-else>{{ (p.nickname || p.username || '?').slice(0, 1) }}</span>
          </div>
          <div class="head-meta">
            <div class="name" tabindex="0" role="button" :aria-label="'查看' + (p.nickname || p.username) + '的主页'" @keydown.enter.prevent.self="goUser(p)" @keydown.space.prevent.self="goUser(p)" @click="goUser(p)">{{ p.nickname || p.username }}</div>
            <div class="time">{{ timeAgo(p.created_at) }}</div>
          </div>
          <span v-if="p.tag" class="tag">#{{ p.tag }}</span>
        </div>

        <h3 class="post-title" tabindex="0" role="button" :aria-expanded="detailId === p.id" @keydown.enter.prevent.self="toggleDetail(p)" @keydown.space.prevent.self="toggleDetail(p)" @click="toggleDetail(p)">{{ p.title }}</h3>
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
            <input v-model="commentDraft" aria-label="写评论" placeholder="写评论…" @keyup.enter="submitComment" />
            <button type="button" :disabled="!commentDraft.trim()" @click="submitComment">发送</button>
          </div>
        </div>
      </article>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import toast from '@/utils/toast.js'
import { useRouter } from 'vue-router'

import api from '@/utils/api.js'
import { useAuthStore } from '@/stores/auth.js'
import AppIcon from '@/design/AppIcon.vue'
import EmptyState from '@/components/EmptyState.vue'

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

// ── P1-14：话题统计与封面（只读现有接口，不改后端） ──
// 热度口径：话题下全部帖子的（点赞数 + 评论数）之和；帖子数 = 该话题的帖子条数。
// 封面口径：话题名与笔记科目（docs.type）同名时，取该科目下热度最高笔记的
// 真实封面（docs.cover）；无封面时卡片用暖纸纯色底 + 衬线首字兜底，不造假图。
const allPosts = ref([])
const sortBy = ref('heat') // 'heat' | 'count'，默认按热度
const docCoverByType = ref({})

const tagStatsMap = computed(() => {
  const m = new Map()
  for (const p of allPosts.value) {
    const t = (p.tag || '').trim()
    if (!t) continue
    let s = m.get(t)
    if (!s) { s = { tag: t, count: 0, heat: 0, authors: new Set(), latest: '' }; m.set(t, s) }
    s.count += 1
    s.heat += (p.likes_count || 0) + (p.comments_count || 0)
    if (p.user_id) s.authors.add(p.user_id)
    if (p.created_at && (!s.latest || p.created_at > s.latest)) s.latest = p.created_at
  }
  return m
})

const topicList = computed(() => {
  const list = [...tagStatsMap.value.values()].map(s => ({
    tag: s.tag, count: s.count, heat: s.heat,
    authors: s.authors.size, latest: s.latest,
    cover: docCoverByType.value[s.tag] || ''
  }))
  if (list.length) {
    const byHeat = (a, b) => (b.heat - a.heat) || (b.count - a.count) || a.tag.localeCompare(b.tag, 'zh')
    const byCount = (a, b) => (b.count - a.count) || (b.heat - a.heat) || a.tag.localeCompare(b.tag, 'zh')
    return list.sort(sortBy.value === 'count' ? byCount : byHeat)
  }
  // 统计尚未拉到时，用接口返回的 tags 兜底（零数据、不造数）
  return tags.value.map(t => ({ tag: t, count: 0, heat: 0, authors: 0, latest: '', cover: docCoverByType.value[t] || '' }))
})

const currentTopic = computed(() => {
  if (!tag.value) return null
  const hit = topicList.value.find(t => t.tag === tag.value)
  if (hit) return hit
  // 统计里没有该话题（极少见：统计拉取失败），用当前页可见帖子诚实降级
  return {
    tag: tag.value, count: items.value.length,
    heat: items.value.reduce((s, p) => s + (p.likes_count || 0) + (p.comments_count || 0), 0),
    authors: new Set(items.value.map(p => p.user_id).filter(Boolean)).size,
    latest: '', cover: ''
  }
})

async function loadStats() {
  // 拉全量帖子做话题统计：/topics 单页最多 50 条，翻页直到取完（最多 5 页防死循环）
  try {
    const posts = []
    for (let page = 1; page <= 5; page++) {
      const r = await api.get('/topics', { params: { size: 50, page } })
      const batch = r.data.items || []
      posts.push(...batch)
      if (batch.length < 50) break
    }
    allPosts.value = posts
  } catch (e) { /* 统计失败不阻塞正文 */ }
  // 封面：取各科目下热度最高且有封面的笔记
  try {
    const r = await api.get('/docs', { params: { scope: 'public' } })
    const docs = Array.isArray(r.data) ? r.data : (r.data.items || [])
    const best = {}
    for (const d of docs) {
      if (!d.cover || !d.type) continue
      const heat = (d.likes_count || 0) + (d.comments_count || 0)
      if (!best[d.type] || heat > best[d.type].heat) best[d.type] = { cover: d.cover, heat }
    }
    const m = {}
    for (const k of Object.keys(best)) m[k] = best[k].cover
    docCoverByType.value = m
  } catch (e) { /* 封面失败则全部走纯色首字兜底 */ }
}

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
    toast.error(e.response?.data?.error || '评论失败')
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
    toast.success('已发布')
    composeOpen.value = false
    form.value = { title: '', content: '', tag: '' }
    await load()
    await loadStats()
  } catch (e) {
    toast.error(e.response?.data?.error || '发布失败')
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

onMounted(() => { load(); loadStats() })
</script>

<style scoped>
.tp-page { max-width: var(--content-narrow); margin: 0 auto; padding: var(--page-pad-top) 20px 90px; }

.tp-hero {
  display: flex; align-items: flex-end; justify-content: space-between;
  gap: var(--sp-3); margin-bottom: 18px;
}
.kicker { font-size: var(--fs-xs); letter-spacing: 2px; color: var(--text2); margin: 0 0 6px; }
.title { font-size: var(--title-lg); font-weight: var(--fw-xbold); margin: 0 0 6px; }
.grad {
  background: var(--brand-1);
  -webkit-background-clip: text; background-clip: text; color: transparent;
}
.desc { color: var(--text2); font-size: 13.5px; margin: 0; }

.post-btn {
  flex-shrink: 0; border: none; border-radius: 999px; padding: 10px 18px;
  font-size: var(--fs-md); font-weight: var(--fw-bold); cursor: pointer; color: #fff;
  background: var(--brand-1);
  box-shadow: 0 8px 20px color-mix(in srgb, var(--brand-1) 25%, transparent);
}

.compose {
  border-radius: var(--r-lg); border: 1px solid color-mix(in srgb, var(--brand-1) 30%, var(--border));
  background: var(--card-bg); padding: 14px; margin-bottom: 14px;
  display: flex; flex-direction: column; gap: var(--sp-2);
  box-shadow: 0 10px 28px color-mix(in srgb, var(--brand-1) 8%, transparent);
}
.compose input, .compose textarea {
  width: 100%; box-sizing: border-box;
  border-radius: 10px; border: 1px solid var(--border);
  background: var(--bg); color: var(--text1);
  padding: 11px var(--sp-3); font-size: 14px; font-family: inherit;
}
.compose .c-title { font-weight: var(--fw-semi); }
.compose-foot { display: flex; align-items: center; gap: var(--sp-2); flex-wrap: wrap; }
.compose-foot .tag-input { flex: 1; min-width: 120px; font-size: var(--fs-md); }
.compose-acts { display: flex; gap: var(--sp-2); }
.compose-acts button {
  border-radius: 999px; padding: var(--sp-2) var(--sp-4); font-size: var(--fs-md); cursor: pointer;
  border: 1px solid var(--border); background: transparent; color: var(--text1);
}
.compose-acts button.primary {
  border: none; color: #fff; font-weight: var(--fw-bold);
  background: var(--brand-1);
}
.compose-acts button.primary:disabled { opacity: .5; }

.tag-rail {
  display: flex; gap: var(--sp-2); overflow-x: auto; scrollbar-width: none;
  margin-bottom: 14px; padding-bottom: 2px;
}
.tag-rail::-webkit-scrollbar { display: none; }
.tag-chip {
  flex: 0 0 auto; padding: 6px var(--sp-3); border-radius: 999px;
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
  border-radius: var(--r-lg); border: 1px solid var(--border);
  background: var(--card-bg); padding: var(--sp-4) var(--sp-4) var(--sp-3);
  transition: border-color .15s;
}
.post:hover { border-color: color-mix(in srgb, var(--brand-1) 25%, var(--border)); }
.post-head { display: flex; align-items: center; gap: 10px; margin-bottom: 10px; }
.ava {
  width: 34px; height: 34px; border-radius: 50%; overflow: hidden;
  background: var(--bg-soft); display: flex; align-items: center; justify-content: center;
  font-weight: var(--fw-bold); font-size: var(--fs-md); cursor: pointer; flex-shrink: 0;
}
.ava img { width: 100%; height: 100%; object-fit: cover; }
.head-meta { flex: 1; min-width: 0; }
.name { font-size: var(--fs-md); font-weight: var(--fw-bold); cursor: pointer; }
.time { font-size: 11.5px; color: var(--text2); }
.tag {
  flex-shrink: 0; font-size: 11.5px; color: var(--brand-1);
  background: color-mix(in srgb, var(--brand-1) 10%, transparent);
  padding: 3px var(--sp-2); border-radius: 999px;
}
.post-title { margin: 0 0 6px; font-size: var(--fs-lg); line-height: 1.4; cursor: pointer; }
.post-content {
  margin: 0 0 10px; font-size: 13.5px; color: var(--text2); line-height: 1.65;
  display: -webkit-box; -webkit-line-clamp: 3; line-clamp: 3; -webkit-box-orient: vertical; overflow: hidden;
  cursor: pointer;
}
.post-content.open {
  display: block; -webkit-line-clamp: unset; line-clamp: unset; overflow: visible;
}
.post-acts { display: flex; gap: var(--sp-4); }
.post-acts button {
  border: none; background: none; color: var(--text2); font-size: 12.5px; cursor: pointer; padding: 0;
  display: inline-flex; align-items: center; gap: var(--sp-1);
}
.post-acts button .app-ic { width: 14px; height: 14px; }
.post-acts button.on { color: var(--brand-1); }

.detail-box {
  margin-top: var(--sp-3); padding-top: var(--sp-3); border-top: 1px solid var(--border);
}
.c-item { font-size: var(--fs-md); margin-bottom: var(--sp-2); line-height: 1.55; }
.c-item b { margin-right: 6px; color: var(--text1); }
.c-item span { color: var(--text2); }
.c-empty { font-size: 12.5px; color: var(--text2); padding: 6px 0 10px; }
.c-bar { display: flex; gap: var(--sp-2); margin-top: var(--sp-2); }
.c-bar input {
  flex: 1; min-width: 0; border-radius: 999px; border: 1px solid var(--border);
  background: var(--bg); color: var(--text1); padding: var(--sp-2) 14px; font-size: var(--fs-md);
}
.c-bar button {
  border: none; border-radius: 999px; padding: var(--sp-2) 14px; font-size: var(--fs-md); cursor: pointer;
  color: #fff; font-weight: var(--fw-semi); background: var(--brand-1);
}
.c-bar button:disabled { opacity: .45; }

.empty { text-align: center; color: var(--text2); padding: 40px 10px; font-size: var(--fs-md); }
.empty.big { padding: 56px var(--sp-4); display: flex; flex-direction: column; align-items: center; gap: var(--sp-3); }

/* P1-14：话题总览（封面 + 排序）与话题页简介 */
.topics-sec { margin-bottom: var(--sp-4); }
.topics-head { display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap; margin-bottom: 10px; }
.topics-title { display: inline-flex; align-items: center; gap: 6px; font-size: var(--fs-lg); font-weight: var(--fw-xbold); margin: 0; }
.topics-title .app-ic { width: 16px; height: 16px; color: var(--brand-1); }
.sort-seg { display: inline-flex; gap: var(--sp-1); padding: 3px; border: 1px solid var(--border); border-radius: 999px; background: var(--card-bg); }
.sort-seg button { display: inline-flex; align-items: center; gap: var(--sp-1); border: none; background: transparent; color: var(--text2); font-size: 12.5px; padding: 6px var(--sp-3); border-radius: 999px; cursor: pointer; white-space: nowrap; }
.sort-seg button .app-ic { width: 13px; height: 13px; }
.sort-seg button.on { background: var(--brand-1); color: #fff; font-weight: var(--fw-bold); }
.topic-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(200px, 1fr)); gap: var(--sp-3); }
.topic-card { display: block; width: 100%; text-align: left; padding: 0; overflow: hidden; border-radius: var(--r-lg); border: 1px solid var(--border); background: var(--card-bg); cursor: pointer; font-family: inherit; color: var(--text1); }
.topic-card:hover { border-color: color-mix(in srgb, var(--brand-1) 30%, var(--border)); }
.tc-cover { display: flex; align-items: center; justify-content: center; height: 96px; background: var(--bg-soft); overflow: hidden; }
.tc-cover img { width: 100%; height: 100%; object-fit: cover; display: block; }
.tc-char { font-family: var(--font-display); font-size: 40px; font-weight: var(--fw-bold); color: var(--brand-1); line-height: 1; }
.tc-body { display: flex; flex-direction: column; gap: var(--sp-1); padding: var(--sp-3) 14px 14px; }
.tc-name { font-family: var(--font-display); font-size: var(--fs-lg); font-weight: var(--fw-bold); }
.tc-meta { display: flex; align-items: center; gap: 6px; font-size: 12.5px; color: var(--text2); }
.tc-num { white-space: nowrap; }
.tc-dot { color: var(--text2); }
.tc-latest { font-size: var(--fs-sm); color: var(--text2); }
.topic-intro { border: 1px solid var(--border); border-radius: var(--r-lg); background: var(--card-bg); padding: var(--sp-4); margin-bottom: 14px; }
.ti-back { border: none; background: none; color: var(--brand-1); font-size: var(--fs-md); font-weight: var(--fw-bold); cursor: pointer; padding: 0 0 var(--sp-2); }
.ti-name { font-family: var(--font-display); font-size: 22px; margin: 0 0 var(--sp-1); }
.ti-desc { color: var(--text2); font-size: var(--fs-md); margin: 0 0 var(--sp-3); }
.ti-stats { display: flex; flex-wrap: wrap; gap: var(--sp-2) 18px; }
.ti-stat { display: inline-flex; align-items: center; gap: var(--sp-1); font-size: var(--fs-md); color: var(--text2); white-space: nowrap; }
.ti-stat .app-ic { width: 14px; height: 14px; color: var(--brand-1); }
.ti-stat b { color: var(--text1); white-space: nowrap; }

@media (max-width: 720px) {
  .tp-page { padding: var(--page-pad-top) 14px 76px; }
  .title { font-size: var(--title-md); }
  .tp-hero { flex-direction: column; align-items: stretch; }
  .post-btn { width: 100%; }
  .topic-grid { grid-template-columns: 1fr; }
  .tc-cover { height: 84px; }
}
</style>
