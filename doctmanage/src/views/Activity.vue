<!-- 动态：笔记更新时间线（按更新时间倒序，按天分组）
     两个维度：我的动态（仅本人可见）/ 关注的人（关注的人的公开笔记更新）。
     每条带摘要、作者、发布/更新动作，点卡片进全屏阅读器；分页渲染（每页 10 条，
     到底自动加载 + 手动“加载更多”）；空状态按场景给引导入口。 -->
<template>
  <div class="activity-page">
    <header class="act-head">
      <h1 class="act-title">动态</h1>
      <span v-if="auth.isLogin" class="act-count">{{ total }} 条</span>
    </header>
    <p class="act-sub">{{ scopeSub }}</p>

    <div v-if="auth.isLogin" class="scope-tabs" role="tablist">
      <button class="scope-tab" :class="{ on: scope === 'mine' }" @click="setScope('mine')">
        <AppIcon name="user" /> 我的动态
      </button>
      <button class="scope-tab" :class="{ on: scope === 'following' }" @click="setScope('following')">
        <AppIcon name="users" /> 关注的人
        <span v-if="followingLoaded && followingCount > 0" class="scope-num">{{ followingCount }}</span>
      </button>
    </div>

    <div v-if="typeOptions.length > 1" class="act-filters">
      <button class="af-chip" :class="{ on: typeFilter === '' }" @click="setType('')">全部</button>
      <button v-for="t in typeOptions" :key="t" class="af-chip" :class="{ on: typeFilter === t }" @click="setType(t)">{{ t }}</button>
    </div>

    <div v-if="loading" class="empty">加载中…</div>
    <div v-else-if="!auth.isLogin" class="empty empty-guide">
      <span class="eg-icon"><AppIcon name="user" /></span>
      <p class="eg-title">登录后查看动态</p>
      <p class="eg-desc">动态时间线需要登录后才能看到。</p>
      <div class="eg-actions">
        <button class="eg-btn primary" @click="router.push({ path: '/login', query: { redirect: '/zhiyu/activity' } })">去登录</button>
      </div>
    </div>
    <div v-else-if="loadError" class="empty empty-guide">
      <span class="eg-icon"><AppIcon name="refresh" /></span>
      <p class="eg-title">加载失败</p>
      <p class="eg-desc">{{ loadError }}，请检查网络后重试。</p>
      <div class="eg-actions">
        <button class="eg-btn primary" @click="retry">重新加载</button>
      </div>
    </div>
    <div v-else-if="filteredRecords.length === 0" class="empty empty-guide">
      <template v-if="typeFilter">
        <span class="eg-icon"><AppIcon name="search" /></span>
        <p class="eg-title">这个分类下暂无动态</p>
        <p class="eg-desc">换个分类看看，或者清除筛选查看全部动态。</p>
        <div class="eg-actions">
          <button class="eg-btn primary" @click="setType('')">清除筛选</button>
        </div>
      </template>
      <template v-else-if="scope === 'following' && followingCount === 0">
        <span class="eg-icon"><AppIcon name="users" /></span>
        <p class="eg-title">你还没有关注任何人</p>
        <p class="eg-desc">关注后，这里会显示他们新发布或更新的公开笔记。</p>
        <div class="eg-actions">
          <button class="eg-btn primary" @click="router.push('/zhiyu/friends')">去发现用户</button>
          <button class="eg-btn" @click="router.push('/zhiyu/notes')">去广场看看</button>
        </div>
      </template>
      <template v-else-if="scope === 'following'">
        <span class="eg-icon"><AppIcon name="clock" /></span>
        <p class="eg-title">关注的人最近没有新动态</p>
        <p class="eg-desc">他们还没发布新的公开笔记，过段时间再来看看。</p>
        <div class="eg-actions">
          <button class="eg-btn primary" @click="router.push('/zhiyu/notes')">去广场看看</button>
          <button class="eg-btn" @click="router.push('/zhiyu/friends')">去发现用户</button>
        </div>
      </template>
      <template v-else>
        <span class="eg-icon"><AppIcon name="pen" /></span>
        <p class="eg-title">还没有动态</p>
        <p class="eg-desc">写下第一篇笔记，动态时间线就会出现在这里。</p>
        <div class="eg-actions">
          <button class="eg-btn primary" @click="router.push('/zhiyu/admin')">去书房写第一篇</button>
          <button class="eg-btn" @click="router.push('/zhiyu/notes')">去广场看看</button>
        </div>
      </template>
    </div>
    <div v-else class="act-list">
      <div class="act-day" v-for="day in grouped" :key="day.label">
        <p class="day-label">{{ day.label }} <span class="day-count">{{ day.items.length }} 条</span></p>
        <div class="day-items">
          <article class="act-item" v-for="r in day.items" :key="r.id" @click="goDoc(r)" tabindex="0" role="button" @keydown.enter.prevent.self="goDoc(r)" @keydown.space.prevent.self="goDoc(r)">
            <div class="act-top">
              <span class="act-avatar"><img loading="lazy" decoding="async" v-if="r.authorAvatar" :src="r.authorAvatar" alt="" @error="onAvatarError(r)" /><span v-else>{{ r.authorInitial }}</span></span>
              <span class="act-author">{{ r.authorName }}</span>
              <span class="act-action" :class="{ 'is-new': r.action === '发布' }">{{ r.action }}</span>
              <span class="act-time">{{ fmtTime(r.updated_at || r.created_at) }}</span>
            </div>
            <div class="act-main">
              <span class="act-type" :style="{ color: r.color, borderColor: r.color + '55', background: r.color + '14' }">{{ r.type }}</span>
              <span class="act-title">{{ r.title }}</span>
            </div>
            <p v-if="r.excerpt" class="act-excerpt">{{ r.excerpt }}</p>
            <div class="act-meta">
              <span class="m-item"><AppIcon name="heart" /> {{ r.likes_count || 0 }}</span>
              <span class="m-item"><AppIcon name="star" /> {{ r.favorites_count || 0 }}</span>
              <span class="m-item"><AppIcon name="chat" /> {{ r.comments_count || 0 }}</span>
              <span class="act-go">查看全文 →</span>
            </div>
          </article>
        </div>
      </div>
      <div :ref="setSentinel" class="load-sentinel" aria-hidden="true"></div>
      <div v-if="hasMore" class="more-wrap">
        <button class="more-btn" type="button" @click="showMore">加载更多（还剩 {{ remaining }} 条）</button>
      </div>
      <p v-else-if="filteredRecords.length > PAGE_STEP" class="list-end">— 已经到底了 —</p>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { useRouter } from 'vue-router'
import api from '@/utils/api.js'
import { cleanText } from '@/utils/mdText.js'
import { useAuthStore } from '@/stores/auth.js'
import AppIcon from '@/design/AppIcon.vue'

const router = useRouter()
const auth = useAuthStore()
const PAGE_STEP = 10

const scope = ref('mine') // mine | following
const loading = ref(true)
const loadError = ref('')
const mineDocs = ref([])
const publicDocs = ref([]) // 缓存：公开笔记，关注筛选在前端做（后端 /api/docs 暂无分页/作者参数）
const followingIds = ref(new Set())
const followingLoaded = ref(false)
const followingLoading = ref(false)
const followingCount = computed(() => followingIds.value.size)
const visibleCount = ref(PAGE_STEP)
const brokenAvatars = ref(new Set())

const scopeSub = computed(() => scope.value === 'mine'
  ? '你的笔记更新时间线，仅本人可见。'
  : '你关注的人的公开笔记更新。')

const loadMine = async () => {
  if (!mineDocs.value.length) loading.value = true // 已有动态时静默刷新，不塌成加载中
  try {
    const res = await api.get('/docs?scope=mine&t=' + Date.now())
    mineDocs.value = res.data || []
    loadError.value = ''
  } catch (e) { if (!mineDocs.value.length) loadError.value = '我的动态加载失败' }
  loading.value = false
}

// 关注关系走现有的 follows 接口：/users/{id}/following；
// 关注的人的动态 = 公开笔记中作者在关注列表里的那些
const loadFollowing = async () => {
  if (followingLoaded.value || followingLoading.value) return
  followingLoading.value = true
  try {
    const meId = auth.user?.id
    if (!meId) { followingIds.value = new Set(); followingLoaded.value = true; return }
    const res = await api.get('/users/' + meId + '/following')
    followingIds.value = new Set((res.data || []).map((u) => u.id))
    if (followingIds.value.size > 0) {
      const pub = await api.get('/docs?scope=public&t=' + Date.now())
      publicDocs.value = pub.data || []
    }
    followingLoaded.value = true
  } catch (e) { loadError.value = '关注的人加载失败' }
  followingLoading.value = false
}

const setScope = async (s) => {
  if (scope.value === s) return
  scope.value = s
  typeFilter.value = ''
  visibleCount.value = PAGE_STEP
  if (s === 'following' && !followingLoaded.value) {
    loading.value = true
    loadError.value = ''
    await loadFollowing()
    loading.value = false
  }
}

const retry = async () => {
  loadError.value = ''
  if (scope.value === 'following') {
    followingLoaded.value = false
    loading.value = true
    await loadFollowing()
    loading.value = false
  } else {
    await loadMine()
  }
}

const onNetBack = () => { if (auth.isLogin && !document.hidden) loadMine() }
onMounted(() => { if (auth.isLogin) loadMine(); else loading.value = false; window.addEventListener('zhiyu:net-recovered', onNetBack); document.addEventListener('visibilitychange', onNetBack) })
onUnmounted(() => { window.removeEventListener('zhiyu:net-recovered', onNetBack); document.removeEventListener('visibilitychange', onNetBack) })

// 暖纸配色：铜棕/赭石/青绿/印红/橄榄，不用蓝紫
const TYPE_COLORS = {
  高等数学: '#9a6a35',
  中学公式: '#c08a4e',
  线性代数: '#2f7d6d',
  概率论: '#b4442c',
  数据结构: '#7a7a3a',
  计算机组成原理: '#8a5a2b',
  操作系统: '#5f7a61',
  计算机网络: '#a4713b',
  英语: '#96703f',
  政治: '#a0522d',
}

const toRecord = (d, isMine) => {
  const created = new Date(d.created_at || 0).getTime()
  const updated = new Date(d.updated_at || d.created_at || 0).getTime()
  const ex = cleanText(d.content || '')
  const name = isMine ? '我' : (d.author_nickname || d.author_username || '佚名')
  const initialName = isMine ? (auth.user?.nickname || auth.user?.username || '我') : name
  return {
    id: d.id, type: d.type, title: d.title, slug: d.slug, public_id: d.public_id,
    excerpt: ex.length > 90 ? ex.slice(0, 90) + '…' : ex,
    authorName: name,
    authorAvatar: brokenAvatars.value.has(d.user_id) ? '' : (isMine ? (auth.user?.avatar || '') : (d.author_avatar || '')),
    authorInitial: (initialName || '知').slice(0, 1),
    user_id: d.user_id,
    updated_at: d.updated_at || d.created_at, created_at: d.created_at,
    // 创建后 5 分钟内只有一次写入 → 发布；之后再改 → 更新
    action: (updated - created) <= 5 * 60 * 1000 ? '发布' : '更新',
    color: TYPE_COLORS[d.type] || '#9a6a35',
    likes_count: d.likes_count || 0,
    favorites_count: d.favorites_count || 0,
    comments_count: d.comments_count || 0,
  }
}

const records = computed(() => {
  const list = scope.value === 'mine'
    ? (mineDocs.value || []).map((d) => toRecord(d, true))
    : (publicDocs.value || []).filter((d) => followingIds.value.has(d.user_id)).map((d) => toRecord(d, false))
  return list.sort((a, b) => (b.updated_at || '').localeCompare(a.updated_at || ''))
})

const typeFilter = ref('')
const setType = (t) => { typeFilter.value = t; visibleCount.value = PAGE_STEP }
const typeOptions = computed(() => [...new Set(records.value.map((r) => r.type).filter(Boolean))])
const filteredRecords = computed(() => typeFilter.value ? records.value.filter((r) => r.type === typeFilter.value) : records.value)
const total = computed(() => filteredRecords.value.length)

// 分页渲染：每次只多渲染 PAGE_STEP 条（与广场同一套做法）
const visibleRecords = computed(() => filteredRecords.value.slice(0, visibleCount.value))
const hasMore = computed(() => visibleCount.value < filteredRecords.value.length)
const remaining = computed(() => filteredRecords.value.length - visibleCount.value)
const showMore = () => { visibleCount.value += PAGE_STEP }

// 到底自动加载：哨兵进入视口且用户已滚动过时追加一页（短列表不自动全拉，仍留手动按钮）
let io = null
const setSentinel = (el) => {
  if (io) io.disconnect()
  if (!el) return
  if (!io) {
    io = new IntersectionObserver((entries) => {
      if (entries[0]?.isIntersecting && hasMore.value && window.scrollY > 100) showMore()
    }, { rootMargin: '240px' })
  }
  io.observe(el)
}
onUnmounted(() => { if (io) io.disconnect() })

const fmtDay = (s) => {
  const d = (s || '').slice(0, 10)
  const today = new Date().toISOString().slice(0, 10)
  const yest = new Date(Date.now() - 86400000).toISOString().slice(0, 10)
  if (d === today) return '今天'
  if (d === yest) return '昨天'
  return d
}
const fmtTime = (s) => (s || '').slice(11, 16) || (s || '').slice(0, 10)

const grouped = computed(() => {
  const map = new Map()
  visibleRecords.value.forEach((r) => {
    const k = fmtDay(r.updated_at)
    if (!map.has(k)) map.set(k, [])
    map.get(k).push(r)
  })
  return Array.from(map.entries()).map(([label, items]) => ({ label, items }))
})

const onAvatarError = (r) => { brokenAvatars.value.add(r.user_id) }
const goDoc = (r) => {
  const key = r.public_id || r.id
  if (key) router.push('/zhiyu/notes/' + key)
}
</script>

<style scoped>
/* 维度切换：我的动态 / 关注的人 */
.scope-tabs { display: flex; gap: var(--sp-2); margin: 0 0 var(--sp-4); }
.scope-tab {
  display: inline-flex; align-items: center; gap: 6px;
  padding: var(--sp-2) 18px; border-radius: 999px; cursor: pointer;
  border: 1px solid var(--border); background: var(--btn-bg);
  color: var(--text2); font-size: 13.5px;
}
.scope-tab .app-ic { width: 15px; height: 15px; }
.scope-tab:hover { color: var(--brand-1); border-color: color-mix(in srgb, var(--brand-1) 40%, transparent); }
.scope-tab.on { color: #fff; border-color: transparent; background: var(--brand-1); }
.scope-num {
  font-size: 11.5px; padding: 1px 7px; border-radius: 999px;
  background: color-mix(in srgb, var(--brand-1) 14%, transparent); color: var(--brand-1);
}
.scope-tab.on .scope-num { background: rgba(255, 255, 255, .25); color: #fff; }

/* 标签：单行横向滚动，不换行占四排（跟广场话题栏同款） */
.act-filters {
  display: flex; flex-wrap: nowrap; gap: var(--sp-2); margin: 0 0 22px;
  overflow-x: auto; scrollbar-width: none; -webkit-overflow-scrolling: touch;
}
.act-filters::-webkit-scrollbar { display: none; }
.af-chip {
  flex-shrink: 0;
  padding: 6px var(--sp-4); border-radius: 999px; cursor: pointer;
  border: 1px solid var(--border); background: var(--btn-bg);
  color: var(--text2); font-size: 12.5px;
  transition: all .2s;
}
.af-chip:hover { color: var(--brand-1); border-color: color-mix(in srgb, var(--brand-1) 40%, transparent); }
.af-chip.on {
  color: #fff; border-color: transparent;
  background: var(--brand-1);
}
.activity-page {
  max-width: var(--content-wide);
  margin: 0 auto;
  padding: var(--page-pad-top) 28px 70px;
  min-height: calc(100vh - 60px);
  box-sizing: border-box;
}
/* 页头：应用内页的瘦标题（不要落地页式的大标题 + 渐变字） */
.act-head { display: flex; align-items: baseline; gap: 10px; margin-bottom: 6px; }
.act-title { margin: 0; font-size: var(--title-md); font-weight: 800; color: var(--text1); font-family: var(--font-display); }
.act-count { font-size: 12.5px; color: var(--text2); }
.act-sub { margin: 0 0 18px; font-size: var(--fs-md); color: var(--text2); }

.act-list { display: flex; flex-direction: column; gap: 26px; }
.act-day { }
.day-label {
  font-size: var(--fs-md); font-weight: 700; color: var(--text1);
  margin: 0 0 10px;
  display: flex; align-items: center; gap: var(--sp-2);
}
.day-count { font-size: var(--fs-sm); color: var(--text2); font-weight: 400; }
.day-items {
  display: flex; flex-direction: column; gap: var(--sp-2);
  border-left: 2px solid var(--border);
  padding-left: 18px;
  margin-left: var(--sp-1);
}
.act-item {
  display: flex; flex-direction: column; gap: var(--sp-2);
  padding: 14px var(--sp-4);
  border-radius: 14px;
  background: var(--card-bg);
  border: 1px solid var(--border);
  cursor: pointer;
  transition: border-color .25s, box-shadow .25s, transform .25s;
}
.act-item:hover {
  border-color: color-mix(in srgb, var(--brand-1) 40%, var(--border));
  transform: translateX(4px);
  box-shadow: var(--shadow-1);
}
.act-item:focus-visible { outline: 2px solid var(--brand-1); outline-offset: 2px; }
.act-top { display: flex; align-items: center; gap: var(--sp-2); min-width: 0; }
.act-avatar {
  width: 26px; height: 26px; border-radius: 50%; flex-shrink: 0;
  display: flex; align-items: center; justify-content: center;
  background: color-mix(in srgb, var(--brand-1) 14%, transparent);
  color: var(--brand-1); font-size: var(--fs-sm); font-weight: 700; overflow: hidden;
}
.act-avatar img { width: 100%; height: 100%; object-fit: cover; }
.act-author { font-size: var(--fs-md); font-weight: 600; color: var(--text1); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.act-action { flex-shrink: 0; font-size: var(--fs-xs); padding: 2px var(--sp-2); border-radius: 999px; color: #2f7d6d; background: rgba(47, 125, 109, .12); }
.act-action.is-new { color: var(--brand-1); background: color-mix(in srgb, var(--brand-1) 12%, transparent); }
.act-time { margin-left: auto; flex-shrink: 0; font-size: 12.5px; color: var(--text2); }
.act-main { display: flex; align-items: center; gap: 10px; min-width: 0; }
.act-type {
  flex-shrink: 0;
  font-size: 11.5px;
  padding: 3px 10px;
  border-radius: 999px;
  border: 1px solid;
}
.act-main .act-title { flex: 1; font-size: var(--fs-base); font-weight: 600; color: var(--text1); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.act-excerpt {
  margin: 0; font-size: var(--fs-md); line-height: 1.65; color: var(--text2);
  display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden;
}
.act-meta { display: flex; align-items: center; gap: var(--sp-4); font-size: var(--fs-sm); color: var(--text2); }
.act-meta .m-item { display: inline-flex; align-items: center; gap: var(--sp-1); }
.act-meta .app-ic { width: 14px; height: 14px; }
.act-go { margin-left: auto; display: inline-flex; align-items: center; gap: 2px; color: var(--brand-1); font-weight: 600; }

.load-sentinel { height: 1px; }
.more-wrap { display: flex; justify-content: center; padding: var(--sp-2) 0 var(--sp-1); }
.more-btn {
  padding: 10px var(--sp-6); border-radius: 999px; cursor: pointer;
  border: 1px solid var(--border); background: var(--btn-bg);
  color: var(--text1); font-size: 13.5px;
}
.more-btn:hover { border-color: var(--brand-1); color: var(--brand-1); }
.list-end { text-align: center; font-size: 12.5px; color: var(--text2); margin: var(--sp-2) 0 0; }

.empty { text-align: center; padding: 80px 0; min-height: 40vh; display: flex; align-items: center; justify-content: center; color: var(--text2); border: 1px dashed var(--border); border-radius: var(--r-lg); }
/* 空状态引导：图标 + 标题 + 说明 + 入口按钮 */
.empty-guide { flex-direction: column; gap: var(--sp-2); padding: 56px 20px; }
.eg-icon {
  width: 56px; height: 56px; border-radius: 50%;
  display: flex; align-items: center; justify-content: center;
  background: color-mix(in srgb, var(--brand-1) 12%, transparent);
  color: var(--brand-1); margin-bottom: 6px;
}
.eg-icon .app-ic { width: 26px; height: 26px; }
.eg-title { margin: 0; font-size: var(--fs-base); font-weight: 700; color: var(--text1); }
.eg-desc { margin: 0 0 10px; font-size: var(--fs-md); color: var(--text2); max-width: 420px; }
.eg-actions { display: flex; gap: 10px; flex-wrap: wrap; justify-content: center; }
.eg-btn {
  padding: 9px 20px; border-radius: 999px; cursor: pointer;
  border: 1px solid var(--border); background: var(--btn-bg);
  color: var(--text1); font-size: 13.5px; font-weight: 600;
}
.eg-btn.primary { background: var(--brand-1); border-color: transparent; color: #fff; }

@media (max-width: 720px) {
  .activity-page { padding: var(--page-pad-top) 16px 80px; }
  .act-item { padding: var(--sp-3) 14px; }
  .act-type { padding: 2px var(--sp-2); }
  .day-items { padding-left: var(--sp-3); }
  .act-meta { gap: var(--sp-3); }
  .scope-tab { padding: var(--sp-2) 14px; }
  .scope-tabs { overflow-x: auto; scrollbar-width: none; }
  .scope-tabs::-webkit-scrollbar { display: none; }
}
.login-btn { margin-left: 10px; padding: 6px 18px; border-radius: 999px; border: none; cursor: pointer; color: #fff; background: var(--brand-1); font-size: var(--fs-md); }</style>
