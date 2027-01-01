<!-- 动态：笔记更新时间线（按更新时间倒序，按天分组）
     两个维度：我的动态（仅本人可见）/ 关注的人（关注的人的公开笔记更新）。
     每条带摘要、作者、发布/更新动作，点卡片进全屏阅读器；服务端分页（每页 30 条，
     到底自动续拉 + 手动“加载更多”）；空状态按场景给引导入口。 -->
<template>
  <div class="activity-page">
    <header class="act-head">
      <h1 class="act-title">{{ $t('动态') }}</h1>
      <span v-if="auth.isLogin && !loading && !loadError" class="act-count">{{ $t('{a} 条', { a: total }) }}</span>
    </header>
    <p class="act-sub">{{ scopeSub }}</p>

    <div v-if="auth.isLogin" class="scope-tabs" role="tablist">
      <button class="scope-tab" :class="{ on: scope === 'mine' }" @click="setScope('mine')">
        <AppIcon name="user" /> {{ $t('我的动态') }} </button>
      <button class="scope-tab" :class="{ on: scope === 'following' }" @click="setScope('following')">
        <AppIcon name="users" /> {{ $t('关注的人') }} <span v-if="followingLoaded && followingCount > 0" class="scope-num">{{ followingCount }}</span>
      </button>
    </div>

    <div v-if="typeOptions.length > 1" class="act-filters">
      <button class="af-chip" :class="{ on: typeFilter === '' }" @click="setType('')">{{ $t('全部') }}</button>
      <button v-for="t in typeOptions" :key="t" class="af-chip" :class="{ on: typeFilter === t }" @click="setType(t)">{{ $t(t) }}</button>
    </div>

    <div v-if="refreshWarn" class="act-warn">{{ $t('刷新没成功，下面还是上次的动态') }} <button type="button" @click="retry">{{ $t('重试') }}</button></div>
    <div v-if="loading" class="empty">{{ $t('加载中…') }}</div>
    <div v-else-if="!auth.isLogin" class="empty empty-guide">
      <span class="eg-icon"><AppIcon name="user" /></span>
      <p class="eg-title">{{ $t('登录后查看动态') }}</p>
      <p class="eg-desc">{{ $t('动态时间线需要登录后才能看到。') }}</p>
      <div class="eg-actions">
        <button class="eg-btn primary" @click="router.push({ path: '/login', query: { redirect: route.fullPath } })">{{ $t('去登录') }}</button>
      </div>
    </div>
    <div v-else-if="loadError" class="empty empty-guide">
      <span class="eg-icon"><AppIcon name="refresh" /></span>
      <p class="eg-title">{{ $t('加载失败') }}</p>
      <p class="eg-desc">{{ $t('{a}，请检查网络后重试。', { a: loadError }) }}</p>
      <div class="eg-actions">
        <button class="eg-btn primary" @click="retry">{{ $t('重新加载') }}</button>
      </div>
    </div>
    <div v-else-if="filteredRecords.length === 0" class="empty empty-guide">
      <template v-if="typeFilter">
        <span class="eg-icon"><AppIcon name="search" /></span>
        <p class="eg-title">{{ $t('这个分类下暂无动态') }}</p>
        <p class="eg-desc">{{ $t('换个分类看看，或者清除筛选查看全部动态。') }}</p>
        <div class="eg-actions">
          <button class="eg-btn primary" @click="setType('')">{{ $t('清除筛选') }}</button>
        </div>
      </template>
      <template v-else-if="scope === 'following' && followingCount === 0">
        <span class="eg-icon"><AppIcon name="users" /></span>
        <p class="eg-title">{{ $t('你还没有关注任何人') }}</p>
        <p class="eg-desc">{{ $t('关注后，这里会显示他们新发布或更新的公开笔记。') }}</p>
        <div class="eg-actions">
          <button class="eg-btn primary" @click="router.push('/zhiyu/friends?tab=discover')">{{ $t('去发现用户') }}</button>
          <button class="eg-btn" @click="router.push('/zhiyu/notes')">{{ $t('去广场看看') }}</button>
        </div>
      </template>
      <template v-else-if="scope === 'following'">
        <span class="eg-icon"><AppIcon name="clock" /></span>
        <p class="eg-title">{{ $t('关注的人最近没有新动态') }}</p>
        <p class="eg-desc">{{ $t('他们还没发布新的公开笔记，过段时间再来看看。') }}</p>
        <div class="eg-actions">
          <button class="eg-btn primary" @click="router.push('/zhiyu/notes')">{{ $t('去广场看看') }}</button>
          <button class="eg-btn" @click="router.push('/zhiyu/friends?tab=discover')">{{ $t('去发现用户') }}</button>
        </div>
      </template>
      <template v-else>
        <span class="eg-icon"><AppIcon name="pen" /></span>
        <p class="eg-title">{{ $t('还没有动态') }}</p>
        <p class="eg-desc">{{ $t('写下第一篇笔记，动态时间线就会出现在这里。') }}</p>
        <div class="eg-actions">
          <button class="eg-btn primary" @click="router.push('/zhiyu/admin')">{{ $t('去书房写第一篇') }}</button>
          <button class="eg-btn" @click="router.push('/zhiyu/notes')">{{ $t('去广场看看') }}</button>
        </div>
      </template>
    </div>
    <div v-else class="act-list">
      <div class="act-day" v-for="day in grouped" :key="day.label">
        <p class="day-label">{{ day.label }} <span v-if="day.total" class="day-count">{{ $t('{a} 条', { a: day.total }) }}</span></p>
        <div class="day-items">
          <article class="act-item" v-for="r in day.items" :key="r.key" @click="goDoc(r)" tabindex="0" role="button" @keydown.enter.prevent.self="goDoc(r)" @keydown.space.prevent.self="goDoc(r)">
            <div class="act-top">
              <span class="act-avatar" :role="r.authorKey ? 'button' : undefined" :tabindex="r.authorKey ? 0 : undefined" :aria-label="r.authorKey ? $t('查看{a}的主页', { a: r.authorName }) : undefined" @click.stop="goAuthor(r)" @keydown.enter.stop.prevent="goAuthor(r)" @keydown.space.stop.prevent="goAuthor(r)"><img loading="lazy" decoding="async" v-if="r.authorAvatar" :src="r.authorAvatar" alt="" @error="onAvatarError(r)" /><span v-else>{{ r.authorInitial }}</span></span>
              <span class="act-author" :title="r.authorTitle || undefined" :class="{ link: r.authorKey }" :role="r.authorKey ? 'button' : undefined" :tabindex="r.authorKey ? 0 : undefined" @click.stop="goAuthor(r)" @keydown.enter.stop.prevent="goAuthor(r)" @keydown.space.stop.prevent="goAuthor(r)">{{ r.authorName }}</span>
              <span class="act-action" :class="{ 'is-new': r.action === '发布' }">{{ $t(r.action) }}</span>
              <span class="act-time">{{ fmtTime(r.updated_at || r.created_at) }}</span>
            </div>
            <div class="act-main">
              <span class="act-type" :style="{ color: r.color, borderColor: r.color + '55', background: r.color + '14' }">{{ $t(r.type) }}</span>
              <span class="act-title">{{ r.title }}</span>
            </div>
            <p v-if="r.excerpt" class="act-excerpt">{{ r.excerpt }}</p>
            <div class="act-meta">
              <template v-if="r.isSeries">
                <span class="m-item">{{ $t('共 {a} 篇', { a: r.chapterCount }) }}</span>
                <span class="act-go">{{ $t('查看合集 →') }}</span>
              </template>
              <template v-else>
                <button type="button" class="m-btn" :class="{ on: r.liked }" :disabled="busy.has('like' + r.id)"
                  :aria-label="r.liked ? $t('取消点赞') : $t('点赞')" @click.stop="toggleLike(r)">
                  <AppIcon name="heart" :filled="r.liked" /> {{ r.likes_count || 0 }}</button>
                <button type="button" class="m-btn" :class="{ on: r.faved }" :disabled="busy.has('fav' + r.id)"
                  :aria-label="r.faved ? $t('取消收藏') : $t('收藏')" @click.stop="toggleFav(r)">
                  <AppIcon name="star" :filled="r.faved" /> {{ r.favorites_count || 0 }}</button>
                <button type="button" class="m-btn" :aria-label="$t('看评论')" @click.stop="goComments(r)">
                  <AppIcon name="chat" /> {{ r.comments_count || 0 }}</button>
                <span class="act-go">{{ $t('查看全文 →') }}</span>
              </template>
            </div>
          </article>
        </div>
      </div>
      <div :ref="setSentinel" class="load-sentinel" aria-hidden="true"></div>
      <div v-if="hasMore" class="more-wrap">
        <button class="more-btn" type="button" :disabled="moreLoading" @click="loadMore">{{ moreLoading ? $t('加载中…') : $t('加载更多（还剩 {a} 条）', { a: remaining }) }}</button>
      </div>
      <p v-if="moreError" class="list-end">{{ $t('下一页没加载出来') }} <button type="button" class="more-retry" @click="loadMore">{{ $t('重试') }}</button></p>
      <p v-else-if="!hasMore && filteredRecords.length > 10" class="list-end">{{ $t('— 已经到底了 —') }}</p>
    </div>
  </div>
</template>

<script setup>
import { t as tr } from '@/i18n/index.js'
import { ref, computed, onMounted, onUnmounted, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import api from '@/utils/api.js'
import { cleanText } from '@/utils/mdText.js'
import { useAuthStore } from '@/stores/auth.js'
import AppIcon from '@/design/AppIcon.vue'
import toast from '@/utils/toast.js'
import { humanError } from '@/utils/humanError.js'

const router = useRouter()
const route = useRoute()
const auth = useAuthStore()
// 服务端翻页（五走遗留）：此前我的/关注动态全量拉回前端再切 10 条
// 渲染，笔记多时一打开就拉全部正文预览。每页 30 条，滑到底续拉。
const PAGE_SIZE = 30

// 维度进 URL：刷新/回退/深链落在同一维度（与好友页 tab 同口径）
const scope = ref(route.query.scope === 'following' ? 'following' : 'mine') // mine | following
const loading = ref(true)
const loadError = ref('')
const mineDocs = ref([])
const mineLoaded = ref(false)
const minePage = ref(0)
const mineTotal = ref(0)
const mineHasMore = ref(false)
const publicDocs = ref([]) // 关注的人的公开笔记（服务端 following=1 过滤）
const pubPage = ref(0)
const pubTotal = ref(0)
const pubHasMore = ref(false)
const followingLoaded = ref(false)
const followingLoading = ref(false)
const followingTotal = ref(0) // 真总数（只拉 1 人读 X-Total-Count，不再拉 200 人数数）
const followingCount = computed(() => followingTotal.value)
const brokenAvatars = ref(new Set())
const seriesList = ref([]) // 关注的人的公开合集：章节不散列，合集只占一个入口
const seriesPage = ref(0)
const seriesTotal = ref(0)
const seriesHasMore = ref(false)
const refreshWarn = ref(false)
const busy = ref(new Set())
const remarkMap = ref(new Map()) // 好友备注（单向私有）：动态里认人也认备注，不只好友列表
const typeOptions = ref([]) // 分类 chips 按当前维度向服务端要（/docs/types?scope=）
const moreLoading = ref(false)
const moreError = ref(false)
// 请求序号：切维度/切分类后旧响应回来不许盖新列表
const seq = { mine: 0, following: 0 }

const scopeSub = computed(() => scope.value === 'mine'
  ? tr('只你自己能看')
  : tr('关注的人发的新笔记'))

const typeFilter = ref(route.query.type ? String(route.query.type) : '')

const docsUrl = (which, page) => {
  const base = which === 'mine'
    ? '/docs?scope=mine&sort=updated'
    : '/docs?scope=public&following=1&sort=updated'
  const t = typeFilter.value && typeFilter.value !== '合集'
    ? '&type=' + encodeURIComponent(typeFilter.value) : ''
  return base + t + '&limit=' + PAGE_SIZE + '&page=' + page
}
const wantDocs = (which) => !(which === 'following' && typeFilter.value === '合集')
const wantSeries = () => scope.value === 'following' &&
  (!typeFilter.value || typeFilter.value === '合集')

const loadTypes = async (which) => {
  try {
    const r = await api.get('/docs/types?scope=' + which)
    const types = (r.data || []).map((x) => x.type).filter(Boolean)
    if (which === 'following' && !types.includes('合集')) types.push('合集')
    if (scope.value === which) typeOptions.value = types
  } catch (e) { /* 分类拉失败不拖垮动态：chips 先空着，列表照常 */ }
}

const loadMine = async () => {
  const mySeq = ++seq.mine
  if (!mineDocs.value.length) loading.value = true // 已有动态时静默刷新，不塌成加载中
  try {
    const res = await api.get(docsUrl('mine', 1))
    if (mySeq !== seq.mine) return
    mineDocs.value = res.data || []
    minePage.value = 1
    mineTotal.value = Number(res.headers?.['x-total-count'] ?? mineDocs.value.length)
    mineHasMore.value = res.headers?.['x-has-more'] === '1'
    mineLoaded.value = true
    loadError.value = ''
    refreshWarn.value = false
    moreError.value = false
  } catch (e) {
    if (mySeq !== seq.mine) return
    if (!mineDocs.value.length) loadError.value = tr('我的动态加载失败')
    else refreshWarn.value = true // 留旧列表明说，不装刷新成功
  }
  if (scope.value === 'mine') loading.value = false
  loadTypes('mine')
}

// 关注人数只读真总数头（limit=1）；关注的人的动态 = 服务端
// following=1 过滤后的公开笔记 + 公开合集，各自翻页
const loadFollowing = async (force = false) => {
  if ((followingLoaded.value && !force) || followingLoading.value) return
  followingLoading.value = true
  const mySeq = ++seq.following
  try {
    const meId = auth.user?.id
    if (!meId) { followingLoaded.value = true; return }
    const res = await api.get('/users/' + meId + '/following?limit=1&offset=0')
    if (mySeq !== seq.following) return
    followingTotal.value = Number(res.headers?.['x-total-count'] ?? (res.data || []).length)
    if (followingTotal.value > 0) {
      const jobs = []
      if (wantDocs('following')) jobs.push(api.get(docsUrl('following', 1)))
      else jobs.push(Promise.resolve(null))
      // 章节笔记已被后端从公开列表排除（只占一个入口）；合集本身并进来，
      // 否则关注的人更新合集在动态里完全隐形。合集拉失败不拖垮整页。
      if (wantSeries()) jobs.push(api.get('/series?following=1&limit=' + PAGE_SIZE + '&page=1').catch(() => null))
      else jobs.push(Promise.resolve(null))
      const [pub, ser] = await Promise.all(jobs)
      if (mySeq !== seq.following) return
      // 备注拉失败不拖垮动态：没有备注就显示昵称
      api.get('/friends').then((fr) => {
        remarkMap.value = new Map((fr.data?.list || [])
          .filter((x) => x.status === 'accepted' && x.remark)
          .map((x) => [x.other_id, x.remark]))
      }).catch(() => {})
      if (pub) {
        publicDocs.value = pub.data || []
        pubPage.value = 1
        pubTotal.value = Number(pub.headers?.['x-total-count'] ?? publicDocs.value.length)
        pubHasMore.value = pub.headers?.['x-has-more'] === '1'
      } else { publicDocs.value = []; pubPage.value = 0; pubTotal.value = 0; pubHasMore.value = false }
      if (ser) {
        const body = ser.data?.data || ser.data || {}
        seriesList.value = (body.items || []).filter((x) => (x.chapter_count || 0) > 0)
        seriesPage.value = 1
        seriesTotal.value = Number(body.total ?? seriesList.value.length)
        seriesHasMore.value = !!body.has_more
      } else if (wantSeries()) {
        // 合集首拉失败：不装没有合集，留旧列表（刷新时）或空着等重试
        if (!followingLoaded.value) { seriesList.value = []; seriesTotal.value = 0; seriesHasMore.value = false }
      } else { seriesList.value = []; seriesPage.value = 0; seriesTotal.value = 0; seriesHasMore.value = false }
    } else {
      publicDocs.value = []
      seriesList.value = []
      pubTotal.value = 0; seriesTotal.value = 0
      pubHasMore.value = false; seriesHasMore.value = false
    }
    followingLoaded.value = true
    loadError.value = ''
    refreshWarn.value = false
    moreError.value = false
  } catch (e) {
    if (mySeq !== seq.following) return
    // 已有列表时刷新失败留旧明说；首拉失败才整页报错可重试
    if (followingLoaded.value) refreshWarn.value = true
    else loadError.value = tr('关注的人加载失败')
  } finally {
    followingLoading.value = false
  }
  if (scope.value === 'following') loading.value = false
  loadTypes('following')
}

// 滑到底/点加载更多：续拉下一页（笔记与合集各翻各的），按 id 去重；
// 失败明说可重试，不装已经到底
const loadMore = async () => {
  if (moreLoading.value || !hasMore.value) return
  const which = scope.value
  const mySeq = seq[which]
  moreLoading.value = true
  moreError.value = false
  try {
    if (which === 'mine') {
      const res = await api.get(docsUrl('mine', minePage.value + 1))
      if (mySeq !== seq.mine) return
      const seen = new Set(mineDocs.value.map((d) => d.id))
      mineDocs.value = mineDocs.value.concat((res.data || []).filter((d) => !seen.has(d.id)))
      minePage.value += 1
      mineTotal.value = Number(res.headers?.['x-total-count'] ?? mineTotal.value)
      mineHasMore.value = res.headers?.['x-has-more'] === '1' && (res.data || []).length > 0
    } else {
      const jobs = []
      jobs.push(pubHasMore.value && wantDocs('following')
        ? api.get(docsUrl('following', pubPage.value + 1)) : Promise.resolve(null))
      jobs.push(seriesHasMore.value && wantSeries()
        ? api.get('/series?following=1&limit=' + PAGE_SIZE + '&page=' + (seriesPage.value + 1))
        : Promise.resolve(null))
      const [pub, ser] = await Promise.all(jobs)
      if (mySeq !== seq.following) return
      if (pub) {
        const seen = new Set(publicDocs.value.map((d) => d.id))
        publicDocs.value = publicDocs.value.concat((pub.data || []).filter((d) => !seen.has(d.id)))
        pubPage.value += 1
        pubTotal.value = Number(pub.headers?.['x-total-count'] ?? pubTotal.value)
        pubHasMore.value = pub.headers?.['x-has-more'] === '1' && (pub.data || []).length > 0
      }
      if (ser) {
        const body = ser.data?.data || ser.data || {}
        const seen = new Set(seriesList.value.map((x) => x.id))
        seriesList.value = seriesList.value.concat(
          (body.items || []).filter((x) => (x.chapter_count || 0) > 0 && !seen.has(x.id)))
        seriesPage.value += 1
        seriesTotal.value = Number(body.total ?? seriesTotal.value)
        seriesHasMore.value = !!body.has_more && (body.items || []).length > 0
      }
    }
  } catch (e) {
    if (mySeq === seq[which]) moreError.value = true
  } finally {
    moreLoading.value = false
  }
}

const setScope = async (s) => {
  if (scope.value === s) return
  scope.value = s
  typeFilter.value = ''
  // 错误不串维度：切走后旧维度的加载失败不许挡住新维度
  loadError.value = ''
  moreError.value = false
  const q = { ...route.query, scope: s }
  delete q.type
  router.replace({ query: q })
  if (s === 'following' && !followingLoaded.value) {
    loading.value = true
    await loadFollowing()
    loading.value = false
  } else if (s === 'mine' && !mineLoaded.value) {
    // 深链进关注维度后切回「我的动态」：没拉过必须补拉，
    // 否则空列表被画成「还没有动态」假空状态
    loading.value = true
    await loadMine()
    loading.value = false
  } else {
    // 已加载过的维度切回来：分类 chips 对齐当前维度
    loadTypes(s)
  }
}

const retry = async () => {
  loadError.value = ''
  refreshWarn.value = false
  if (scope.value === 'following') {
    followingLoaded.value = false
    loading.value = true
    await loadFollowing()
    loading.value = false
  } else {
    await loadMine()
  }
}

const onNetBack = () => {
  if (!auth.isLogin || document.hidden) return
  // 刷当前看的维度：关注维度回前台也要新，不只刷我的动态
  if (scope.value === 'following') loadFollowing(true)
  else loadMine()
}
onMounted(() => { if (!auth.isLogin) loading.value = false; else if (scope.value === 'following') { loading.value = true; loadFollowing().finally(() => { loading.value = false }) } else loadMine(); window.addEventListener('zhiyu:net-recovered', onNetBack); document.addEventListener('visibilitychange', onNetBack) })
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
  const nick = d.author_nickname || d.author_username || tr('佚名')
  const remark = isMine ? '' : (remarkMap.value.get(d.user_id) || '')
  const name = isMine ? tr('我') : (remark || nick)
  const initialName = isMine ? (auth.user?.nickname || auth.user?.username || tr('我')) : name
  return {
    key: 'doc-' + d.id,
    id: d.id, type: d.type, title: d.title, slug: d.slug, public_id: d.public_id,
    authorKey: isMine ? '' : (d.author_public_id || d.user_id || ''),
    liked: !!d.liked_by_me, faved: !!d.faved_by_me,
    excerpt: ex.length > 90 ? ex.slice(0, 90) + '…' : ex,
    authorName: name,
    authorTitle: remark ? nick : '',
    authorAvatar: brokenAvatars.value.has(d.user_id) ? '' : (isMine ? (auth.user?.avatar || '') : (d.author_avatar || '')),
    authorInitial: (initialName || tr('知')).slice(0, 1),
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

const fmtLocal = (ts) => {
  const d = new Date(ts)
  const p = (n) => String(n).padStart(2, '0')
  return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate())
    + ' ' + p(d.getHours()) + ':' + p(d.getMinutes()) + ':' + p(d.getSeconds())
}
const seriesRecord = (x) => {
  const nick = x.author_nickname || x.author_username || tr('佚名')
  const remark = remarkMap.value.get(x.user_id) || ''
  const name = remark || nick
  const updated = fmtLocal((x.latest_updated_at || x.updated_at || 0) * 1000)
  const created = fmtLocal((x.created_at || 0) * 1000)
  return {
    key: 'series-' + x.id, id: x.id, isSeries: true, chapterCount: x.chapter_count || 0,
    type: '合集', title: x.title, excerpt: (x.description || '').slice(0, 90),
    authorName: name, authorTitle: remark ? nick : '', authorKey: x.author_public_id || x.user_id || '',
    authorAvatar: brokenAvatars.value.has(x.user_id) ? '' : (x.author_avatar || ''),
    authorInitial: name.slice(0, 1), user_id: x.user_id,
    updated_at: updated, created_at: created,
    action: updated === created ? '发布' : '更新', color: '#9a6a35',
  }
}
const records = computed(() => {
  const list = scope.value === 'mine'
    ? (mineDocs.value || []).map((d) => toRecord(d, true))
    : (publicDocs.value || []).map((d) => toRecord(d, false)) // 服务端已按 following=1 过滤
      .concat((seriesList.value || []).map(seriesRecord))
  return list.sort((a, b) => (b.updated_at || '').localeCompare(a.updated_at || ''))
})

const setType = async (t) => {
  if (typeFilter.value === t) return
  typeFilter.value = t
  moreError.value = false
  // 分类进 URL：刷新/分享链接落在同一分类
  const q = { ...route.query }
  if (t) q.type = t; else delete q.type
  router.replace({ query: q })
  // 分类是服务端筛的（翻页才不漏）：换分类从第一页重拉当前维度
  loading.value = true
  if (scope.value === 'following') {
    followingLoaded.value = false
    await loadFollowing()
  } else {
    await loadMine()
  }
  loading.value = false
}
// 浏览器前进/后退改了 scope/type 时界面跟上
watch(() => [route.query.scope, route.query.type], ([sc, ty]) => {
  const nextScope = sc === 'following' ? 'following' : 'mine'
  if (nextScope !== scope.value) { setScope(nextScope); return }
  const nextType = ty ? String(ty) : ''
  if (nextType !== typeFilter.value) setType(nextType)
})
const filteredRecords = computed(() => typeFilter.value ? records.value.filter((r) => r.type === typeFilter.value) : records.value)
// 总数读服务端真总数（笔记总数 + 合集总数），不拿已加载条数冒充
const total = computed(() => {
  if (scope.value === 'mine') return mineTotal.value
  if (typeFilter.value === '合集') return seriesTotal.value
  return pubTotal.value + (typeFilter.value ? 0 : seriesTotal.value)
})
const hasMore = computed(() => scope.value === 'mine'
  ? mineHasMore.value
  : (pubHasMore.value && wantDocs('following')) || (seriesHasMore.value && wantSeries()))
const remaining = computed(() => Math.max(0, total.value - filteredRecords.value.length))

// 到底自动加载：哨兵进入视口且用户已滚动过时续拉下一页（短列表不自动全拉，仍留手动按钮）
let io = null
const setSentinel = (el) => {
  if (io) io.disconnect()
  if (!el) return
  if (!io) {
    io = new IntersectionObserver((entries) => {
      if (entries[0]?.isIntersecting && hasMore.value && window.scrollY > 100) loadMore()
    }, { rootMargin: '240px' })
  }
  io.observe(el)
}
onUnmounted(() => { if (io) io.disconnect() })

const fmtDay = (s) => {
  const d = (s || '').slice(0, 10)
  // 按本地日期判今天/昨天：用 UTC 时凌晨 0-8 点会把今天标成昨天
  const today = fmtLocal(Date.now()).slice(0, 10)
  const yest = fmtLocal(Date.now() - 86400000).slice(0, 10)
  if (d === today) return tr('今天')
  if (d === yest) return tr('昨天')
  return d
}
const fmtTime = (s) => (s || '').slice(11, 16) || (s || '').slice(0, 10)

const grouped = computed(() => {
  // 当天条数按已加载的筛选结果数；还有下一页时最后一天可能没数全，
  // 那一组不报数，免得把「今天 12 条」说成已加载的 10 条
  const dayTotals = new Map()
  filteredRecords.value.forEach((r) => {
    const k = fmtDay(r.updated_at)
    dayTotals.set(k, (dayTotals.get(k) || 0) + 1)
  })
  const map = new Map()
  filteredRecords.value.forEach((r) => {
    const k = fmtDay(r.updated_at)
    if (!map.has(k)) map.set(k, [])
    map.get(k).push(r)
  })
  const groups = Array.from(map.entries()).map(([label, items]) => ({ label, items, total: dayTotals.get(label) || items.length }))
  if (hasMore.value && groups.length) groups[groups.length - 1].total = 0
  return groups
})

const onAvatarError = (r) => { brokenAvatars.value.add(r.user_id) }
const goDoc = (r) => {
  if (r.isSeries) { router.push('/zhiyu/series/' + r.id); return }
  const key = r.public_id || r.id
  if (key) router.push('/zhiyu/notes/' + key)
}
const goAuthor = (r) => { if (r.authorKey) router.push('/zhiyu/user/' + r.authorKey) }
const goComments = (r) => {
  const key = r.public_id || r.id
  if (key) router.push('/zhiyu/notes/' + key + '?focus=comment')
}
// 点赞/收藏直接在动态里点：乐观更新、失败回滚明说、防连点（与广场同口径）
const findDoc = (id) => (mineDocs.value || []).find((d) => d.id === id)
  || (publicDocs.value || []).find((d) => d.id === id)
const toggleSocial = async (r, kind) => {
  const busyKey = kind + r.id
  if (busy.value.has(busyKey)) return
  const doc = findDoc(r.id)
  if (!doc) return
  const stateKey = kind === 'like' ? 'liked_by_me' : 'faved_by_me'
  const countKey = kind === 'like' ? 'likes_count' : 'favorites_count'
  const before = !!doc[stateKey]
  busy.value = new Set(busy.value).add(busyKey)
  doc[stateKey] = !before
  doc[countKey] = Math.max(0, (doc[countKey] || 0) + (before ? -1 : 1))
  try {
    if (before) await api.delete('/notes/' + r.id + '/' + (kind === 'like' ? 'like' : 'favorite'))
    else await api.post('/notes/' + r.id + '/' + (kind === 'like' ? 'like' : 'favorite'))
  } catch (e) {
    const code = e.response?.data?.error
    if (code === 'already_liked' || code === 'already_favorited') {
      // 别处（手机/另一标签页）已经点过了：目标状态已达成，
      // 保持已赞/已藏不回滚，也不把英文代码弹给用户
      doc[stateKey] = true
    } else {
      doc[stateKey] = before
      doc[countKey] = Math.max(0, (doc[countKey] || 0) + (before ? 1 : -1))
      toast.error(humanError(e, kind === 'like' ? tr('点赞没成功，请重试') : tr('收藏没成功，请重试')))
    }
  } finally {
    const next = new Set(busy.value); next.delete(busyKey); busy.value = next
  }
}
const toggleLike = (r) => toggleSocial(r, 'like')
const toggleFav = (r) => toggleSocial(r, 'fav')
</script>

<style scoped>
/* 维度切换：我的动态 / 关注的人 */
.scope-tabs { display: flex; gap: var(--sp-2); margin: 0 0 10px; }
.scope-tab {
  display: inline-flex; align-items: center; gap: 6px; min-height: 40px;
  padding: var(--sp-2) 16px; border-radius: 999px; cursor: pointer;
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
  display: flex; flex-wrap: nowrap; gap: var(--sp-2); margin: 0 0 12px;
  overflow-x: auto; scrollbar-width: none; -webkit-overflow-scrolling: touch;
}
.act-filters::-webkit-scrollbar { display: none; }
.af-chip {
  flex-shrink: 0; min-height: 40px;
  padding: 6px 14px; border-radius: 999px; cursor: pointer;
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
  padding: var(--page-pad-top) 28px 48px;
  min-height: calc(100vh - 60px);
  box-sizing: border-box;
}
/* 页头：应用内页的瘦标题（不要落地页式的大标题 + 渐变字） */
.act-head { display: flex; align-items: baseline; gap: 10px; margin-bottom: 4px; }
.act-title { margin: 0; font-size: 19px; font-weight: var(--fw-xbold); color: var(--text1); font-family: var(--font-display); }
.act-count { font-size: 12.5px; color: var(--text2); }
.act-sub { margin: 0 0 12px; font-size: var(--fs-sm); color: var(--text2); }

.act-list { display: flex; flex-direction: column; gap: 18px; }
.act-day { }
.day-label {
  font-size: var(--fs-md); font-weight: var(--fw-bold); color: var(--text1);
  margin: 0 0 8px;
  display: flex; align-items: center; gap: var(--sp-2);
}
.day-count { font-size: var(--fs-sm); color: var(--text2); font-weight: 400; }
.day-items {
  display: flex; flex-direction: column; gap: 6px;
  border-left: 2px solid var(--border);
  padding-left: 14px;
  margin-left: var(--sp-1);
}
.act-item {
  display: flex; flex-direction: column; gap: 6px;
  padding: 11px 14px;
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
  color: var(--brand-1); font-size: var(--fs-sm); font-weight: var(--fw-bold); overflow: hidden;
}
.act-avatar img { width: 100%; height: 100%; object-fit: cover; }
.act-author { font-size: var(--fs-md); font-weight: var(--fw-semi); color: var(--text1); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; min-width: 0; }
.act-author.link { cursor: pointer; }
.act-author.link:hover { color: var(--brand-1); }
.act-warn { display: flex; align-items: center; justify-content: center; gap: 10px; margin-bottom: var(--sp-3); padding: 8px 12px; border-radius: var(--r-md); background: color-mix(in srgb, var(--brand-1) 10%, transparent); color: var(--text2); font-size: 13px; }
.act-warn button { border: none; background: none; color: var(--brand-1); font-weight: var(--fw-semi); cursor: pointer; padding: 4px 2px; }
.m-btn { display: inline-flex; align-items: center; gap: var(--sp-1); border: none; background: none; padding: 4px 2px; cursor: pointer; color: var(--text2); font-size: var(--fs-sm); }
.m-btn:hover { color: var(--brand-1); }
.m-btn.on { color: var(--brand-1); font-weight: var(--fw-semi); }
.m-btn:disabled { opacity: .55; cursor: default; }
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
.act-main .act-title { flex: 1; min-width: 0; font-size: var(--fs-base); font-weight: var(--fw-semi); color: var(--text1); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.act-excerpt {
  margin: 0; font-size: var(--fs-md); line-height: 1.55; color: var(--text2);
  display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden;
}
.act-meta { display: flex; align-items: center; gap: var(--sp-4); font-size: var(--fs-sm); color: var(--text2); }
.act-meta .m-item { display: inline-flex; align-items: center; gap: var(--sp-1); }
.act-meta .app-ic { width: 14px; height: 14px; }
.act-go { margin-left: auto; display: inline-flex; align-items: center; gap: 2px; color: var(--brand-1); font-weight: var(--fw-semi); }

.load-sentinel { height: 1px; }
.more-wrap { display: flex; justify-content: center; padding: var(--sp-2) 0 var(--sp-1); }
.more-btn {
  min-height: 40px; padding: 8px 22px; border-radius: 999px; cursor: pointer;
  border: 1px solid var(--border); background: var(--btn-bg);
  color: var(--text1); font-size: 13.5px;
}
.more-btn:hover { border-color: var(--brand-1); color: var(--brand-1); }
.list-end { text-align: center; font-size: 12.5px; color: var(--text2); margin: var(--sp-2) 0 0; }
.more-retry { border: none; background: none; color: var(--brand-1); font-weight: var(--fw-semi); cursor: pointer; padding: 4px 2px; }
.more-btn:disabled { opacity: .6; cursor: default; }

.empty { text-align: center; padding: 40px 0; min-height: 32vh; display: flex; align-items: center; justify-content: center; color: var(--text2); border: 1px dashed var(--border); border-radius: var(--r-lg); }
/* 空状态引导：图标 + 标题 + 说明 + 入口按钮 */
.empty-guide { flex-direction: column; gap: var(--sp-2); padding: 36px 20px; }
.eg-icon {
  width: 48px; height: 48px; border-radius: 50%;
  display: flex; align-items: center; justify-content: center;
  background: color-mix(in srgb, var(--brand-1) 12%, transparent);
  color: var(--brand-1); margin-bottom: 6px;
}
.eg-icon .app-ic { width: 26px; height: 26px; }
.eg-title { margin: 0; font-size: var(--fs-base); font-weight: var(--fw-bold); color: var(--text1); }
.eg-desc { margin: 0 0 10px; font-size: var(--fs-md); color: var(--text2); max-width: 420px; }
.eg-actions { display: flex; gap: 10px; flex-wrap: wrap; justify-content: center; }
.eg-btn {
  min-height: 40px; padding: 9px 18px; border-radius: 999px; cursor: pointer;
  border: 1px solid var(--border); background: var(--btn-bg);
  color: var(--text1); font-size: 13.5px; font-weight: var(--fw-semi);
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
