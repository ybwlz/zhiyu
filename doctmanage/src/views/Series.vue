<!-- 合集（网站版第二片对齐 App）：广场公开合集 + 我的合集，点开看目录，
     整本加入阅览室、追更/取消追更，章节点开进阅读页。 -->
<template>
  <div class="box-page">
    <div class="box-head">
      <button class="box-back" type="button" @click="goBack" :aria-label="$t('返回')">←</button>
      <h1 class="box-title">{{detail ? detail.title : $t('合集')}}</h1>
      <span v-if="!detail && !route.params.id" class="box-count">{{ $t('同一主题的一批文章，像一本书') }}</span>
    </div>

    <div v-if="route.params.id && loading && !detail" class="box-tip">{{ $t('加载中…') }}</div>
    <EmptyState v-else-if="route.params.id && detailError && !detail" icon="refresh" :title="$t('合集没打开')" :text="detailError" :cta-text="$t('重新加载')" @cta="loadDetail(route.params.id)" />
    <template v-else-if="!detail">
      <div class="list-bar">
        <div class="seg">
          <button type="button" :class="{ on: tab === 'square' }" @click="switchTab('square')">{{ $t('广场合集') }}</button>
          <button type="button" :class="{ on: tab === 'mine' }" @click="switchTab('mine')">{{ $t('我的合集') }}</button>
        </div>
        <button v-if="tab === 'mine'" type="button" class="new-btn" @click="$router.push('/zhiyu/series/new')">{{ $t('＋ 新建合集') }}</button>
      </div>
      <div v-if="listError && items.length" class="stale-row">
        <span>{{ $t('刚才没刷新成功，已显示的还在。') }}</span>
        <button type="button" class="more-btn" @click="loadList()">{{ $t('重新加载') }}</button>
      </div>
      <div v-if="loading && !items.length" class="box-tip">{{ $t('加载中…') }}</div>
      <EmptyState v-else-if="listError && !items.length" icon="refresh" :title="$t('合集没加载出来')" :text="listError" :cta-text="$t('重新加载')" @cta="loadList()" />
      <EmptyState v-else-if="!items.length" icon="book" :title="tab === 'mine' ? $t('还没有自己的合集') : $t('广场上还没有合集')"
        :text="tab === 'mine' ? $t('整套文件一次传成一本，或把公开文章编成一本') : $t('等有人把文章编成合集，这里就会出现')"
        :cta-text="tab === 'mine' ? $t('新建合集') : ''" @cta="$router.push('/zhiyu/series/new')" />
      <div class="grid">
        <button v-for="s in items" :key="s.id" type="button" class="card" @click="$router.push('/zhiyu/series/' + s.id)">
          <BookCover :doc="{ title: s.title, cover: s.cover, type: $t('合集') }" size="lg" />
          <span class="card-meta">{{ tab === 'mine' ? mineSeriesMeta(s) : seriesMeta(s) }}</span>
          <span v-if="s.description" class="card-desc">{{ s.description }}</span>
        </button>
      </div>
      <div v-if="moreError" class="more-row"><span class="more-err">{{ moreError }}</span>
        <button type="button" class="more-btn" :disabled="loadingMore" @click="loadMore">{{ $t('重试') }}</button></div>
      <div v-else-if="hasMore" class="more-row">
        <button type="button" class="more-btn" :disabled="loadingMore" @click="loadMore">
          {{loadingMore ? $t('正在加载…') : $t('查看更多合集（共 {a} 本，已显示 {b} 本）', { a: total, b: items.length })}}</button></div>
    </template>

    <template v-else>
      <div class="detail-head">
        <BookCover :doc="{ title: detail.title, cover: detail.cover, type: $t('合集') }" size="lg" />
        <div class="detail-info">
          <p class="detail-meta">{{ seriesMeta(detail) }}<template v-if="detail.follower_count"> {{ $t('· {a} 人追更', { a: detail.follower_count }) }}</template></p>
          <p v-if="detail.description" class="detail-desc">{{ detail.description }}</p>
          <div class="detail-acts">
            <button v-if="firstChapter" type="button" class="primary" @click="$router.push('/zhiyu/notes/' + firstChapter.doc_id)">{{ $t('从第一章开始') }}</button>
            <button v-if="detail.is_mine" type="button" @click="$router.push('/zhiyu/series/' + detail.id + '/edit')">{{ $t('编辑合集') }}</button>
            <button type="button" @click="exportWhole">{{ $t('整本导出') }}</button>
            <template v-if="!detail.is_mine">
              <button v-if="collected" type="button" @click="$router.push('/zhiyu/docs')">{{ $t('已在阅览室 · 去阅览室') }}</button>
              <button v-else type="button" :disabled="!!busyAct" @click="collect">{{busyAct === 'collect' ? $t('加入中…') : collectedCount ? $t('补齐到阅览室（已在 {a}/{b} 章）', { a: collectedCount, b: publicChapterCount }) : $t('整本加入阅览室')}}</button>
              <button type="button" :disabled="!!busyAct" @click="toggleFollow">{{busyAct === 'follow' ? $t('处理中…') : detail.is_following ? $t('已追更') : $t('追更')}}</button>
            </template>
          </div>
          <OpenInAppBar kind="series" :target-key="detail.id" :title="detail.title"
            :is-public="(detail.public_count ?? detail.chapter_count ?? 0) > 0" />
        </div>
      </div>
      <h2 class="toc-title">{{ $t('目录') }}</h2>
      <EmptyState v-if="!detail.chapters?.length" icon="book-open" :title="$t('还没有公开章节')" :text="$t('作者发布章节后会出现在这里')" />
      <button v-for="(c, i) in visibleChapters" :key="c.doc_id" type="button" class="toc-row"
        :disabled="c.visibility !== 'public' && !detail.is_mine"
        @click="$router.push('/zhiyu/notes/' + c.doc_id)">
        <span class="toc-no">{{ i + 1 }}</span>
        <span class="toc-name">{{c.title || $t('未命名')}}</span>
        <span v-if="c.visibility !== 'public'" class="toc-tag">{{ $t('未公开') }}</span>
        <span v-else-if="chapterProgress[c.doc_id]?.finished" class="toc-tag toc-done">{{ $t('已读完') }}</span>
        <span v-else-if="chapterProgress[c.doc_id]?.pct > 0" class="toc-tag">{{ $t('读到 {a}%', { a: chapterProgress[c.doc_id].pct }) }}</span>
        <i>›</i>
      </button>
      <button v-if="(detail.chapters?.length || 0) > chapterShow" type="button" class="toc-more"
        @click="chapterShow += 100"> {{ $t('显示更多章节（已显示 {a} / 共 {b} 章）', { a: chapterShow, b: detail.chapters.length }) }} </button>
    </template>
  </div>
</template>

<script setup>
import { t as tr } from '@/i18n/index.js'
import { ref, computed, watch, onMounted, onUnmounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import toast from '@/utils/toast.js'
import { humanError } from '@/utils/humanError.js'
import api from '@/utils/api.js'
import { seriesMeta } from '@/utils/webSync2.js'
import { mergeSeriesPage, collectToast, enqueueSeriesExport, parseLocalTasks } from '@/utils/webExportSeries.js'
import { mineSeriesMeta } from '@/utils/webSeriesAuthor.js'
import { useAuthStore } from '@/stores/auth.js'
import EmptyState from '@/components/EmptyState.vue'
import BookCover from '@/components/BookCover.vue'
import OpenInAppBar from '@/components/OpenInAppBar.vue'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const tab = ref('square')
const items = ref([])
const detail = ref(null)
const loading = ref(true)
const detailError = ref('')
const listError = ref('')
const page = ref(1)
const total = ref(0)
const hasMore = ref(false)
const loadingMore = ref(false)
const moreError = ref('')
const busyAct = ref('')
const collectedLocal = ref(false)
// 整本已加入按后端每章 in_reading_list 回显：此前只记本次点击，
// 刷新/重进就装没加入过；部分加入（作者新增章）明说还差几章。
const publicChapters = computed(() =>
  (detail.value?.chapters || []).filter(c => c.visibility === 'public'))
const publicChapterCount = computed(() => publicChapters.value.length)
const collectedCount = computed(() =>
  publicChapters.value.filter(c => c.in_reading_list).length)
const collected = computed(() => collectedLocal.value ||
  (publicChapterCount.value > 0 && collectedCount.value >= publicChapterCount.value))
// 目录先显 60 章（2026-12-27 性能批：整套课几百章此前全量建 DOM）
const chapterShow = ref(60)
const visibleChapters = computed(() => (detail.value?.chapters || []).slice(0, chapterShow.value))
// 章节进度：批量接口一次拿全（上限 500 章分批），不再逐章发请求
const chapterProgress = ref({})
async function loadChapterProgress(chapters) {
  chapterProgress.value = {}
  if (!auth.isLogin || !chapters?.length) return
  const ids = chapters.map(c => c.doc_id).filter(Boolean)
  const merged = {}
  try {
    for (let i = 0; i < ids.length; i += 500) {
      const r = await api.post('/reading-progress/batch', { doc_ids: ids.slice(i, i + 500) })
      Object.assign(merged, r.data?.items || {})
    }
    chapterProgress.value = merged
  } catch { /* 进度拉不到目录照常看，不显示进度标，不装读过 */ }
}
const firstChapter = computed(() =>
  (detail.value?.chapters || []).find(c => c.visibility === 'public' || detail.value?.is_mine) || null)
function goBack() {
  if (window.history.length > 1) router.back()
  else router.push(route.params.id ? '/zhiyu/series' : '/zhiyu/notes')
}
const errMsg = (e, d) => humanError(e, d)

let listSeq = 0
async function loadList(keep = false) {
  const curTab = tab.value
  // 回前台刷新保留已翻到的本数（整段重拉），不把人弹回第一页；
  // 超过单页上限（公开 100/我的 500）、或停在半页（分页偏移对不齐）时跳过刷新。
  // 跳过判断必须在递增序号之前：否则在途翻页被作废、按钮永久卡「正在加载」
  const keepLimit = keep && items.value.length ? items.value.length : 50
  const keepCap = curTab === 'mine' ? 500 : 100
  if (keep && (keepLimit > keepCap || (hasMore.value && keepLimit % 50))) return
  const seq = ++listSeq
  loadingMore.value = false // 路由返回/手动重载也复位，不只切 tab
  loading.value = true
  listError.value = ''
  moreError.value = ''
  try {
    const r = await api.get(curTab === 'mine' ? '/series/mine' : '/series', { params: { limit: keepLimit, page: 1 } })
    if (seq !== listSeq) return
    const d = r.data.data || {}
    items.value = d.items || []
    page.value = Math.max(1, Math.ceil(items.value.length / 50))
    total.value = d.total ?? items.value.length
    hasMore.value = !!d.has_more
  } catch (e) {
    if (seq !== listSeq) return
    if (e?.response?.status === 401 && curTab === 'mine') router.push({ path: '/login', query: { redirect: '/zhiyu/series' } })
    else listError.value = errMsg(e, tr('可能是网络不通，合集还在，重新加载看看。'))
  }
  if (seq === listSeq) loading.value = false
}
async function loadMore() {
  if (loadingMore.value || !hasMore.value) return
  const seq = listSeq
  const nextPage = page.value + 1
  loadingMore.value = true
  moreError.value = ''
  try {
    const r = await api.get(tab.value === 'mine' ? '/series/mine' : '/series', { params: { limit: 50, page: nextPage } })
    if (seq !== listSeq) return
    const d = r.data.data || {}
    items.value = mergeSeriesPage(items.value, d.items || [])
    page.value = nextPage
    total.value = d.total ?? total.value
    hasMore.value = !!d.has_more
  } catch (e) {
    if (seq !== listSeq) return
    moreError.value = tr('更多合集没加载出来，已显示的还在，可以重试')
  }
  if (seq === listSeq) loadingMore.value = false
}
function switchTab(t) {
  if (tab.value === t) return
  loadingMore.value = false // 在途 loadMore 会因序号不匹配早退，不复位就永久卡正在加载
  tab.value = t
  items.value = []
  hasMore.value = false
  loadList()
}
async function loadDetail(id) {
  loading.value = true
  detailError.value = ''
  if (!detail.value || String(detail.value.id) !== String(id)) collectedLocal.value = false
  try {
    const r = await api.get('/series/' + id)
    if (String(route.params.id) === String(id)) {
      detail.value = r.data.data
      collectedLocal.value = false // 以每章 in_reading_list 为准，新章不被旧标记掩盖
      loadChapterProgress(detail.value?.chapters)
    }
  }
  catch (e) {
    // 已切到另一本：旧请求的失败不许盖到新合集上报错
    if (String(route.params.id) !== String(id)) return
    // 以前失败就 toast 一下跳回列表：网络抖一下人就被踢出去了，还不知道为啥。
    // 留在本页明说原因，404 说不存在、其余说没加载出来，都能重试或返回。
    detailError.value = e?.response?.status === 404
      ? tr('这个合集不存在，可能已被作者删除。返回上一页看看别的合集吧。')
      : tr('可能是网络不通，合集还在，重新加载看看。')
  }
  if (String(route.params.id) === String(id)) loading.value = false
}
function exportWhole() {
  if (!auth.isLogin) {
    toast.warning(tr('登录后就能整本导出这本合集了'))
    router.push({ path: '/login', query: { redirect: route.fullPath } })
    return
  }
  const key = 'zy_web_tasks'
  const tasks = parseLocalTasks(localStorage.getItem(key))
  const { added, task } = enqueueSeriesExport(tasks, detail.value)
  if (added) {
    localStorage.setItem(key, JSON.stringify([task, ...tasks].slice(0, 30)))
    toast.success(tr('已加入导出队列，去任务中心看进度，导好会自动下载'))
  } else {
    toast.warning(tr('这本已经在导出队列里了，去任务中心看进度'))
  }
  router.push('/zhiyu/tasks')
}
function needLogin() {
  toast.warning(tr('登录后就能整本加入阅览室、追更了'))
  router.push({ path: '/login', query: { redirect: route.fullPath } })
}
async function collect() {
  if (busyAct.value) return
  if (!auth.isLogin) { needLogin(); return }
  busyAct.value = 'collect'
  const wasFollowing = !!detail.value.is_following
  try {
    const collectId = detail.value.id
    const r = await api.post(`/series/${collectId}/collect`)
    // 切到另一本就别把状态写到新合集上；busyAct 必须复位，
    // 否则新合集的加入/追更按钮永久卡死
    if (String(detail.value?.id) !== String(collectId)) { busyAct.value = ''; return }
    const d = r.data.data || {}
    detail.value.is_following = true
    if (!wasFollowing) detail.value.follower_count = (detail.value.follower_count || 0) + 1
    collectedLocal.value = true
    for (const c of detail.value.chapters || []) if (c.visibility === 'public') c.in_reading_list = true
    toast.success(collectToast(d.added ?? 0, d.total ?? detail.value.chapters?.length ?? 0))
  } catch (e) { toast.error(errMsg(e, tr('加入失败，稍后再试'))) }
  busyAct.value = ''
}
async function toggleFollow() {
  if (busyAct.value) return
  if (!auth.isLogin) { needLogin(); return }
  const id = detail.value.id
  const wasFollowing = !!detail.value.is_following
  busyAct.value = 'follow'
  try {
    if (wasFollowing) await api.delete(`/series/${id}/follow`)
    else await api.post(`/series/${id}/follow`)
    // 请求途中切到另一本：状态只认操作的那本，不串到新合集
    if (String(detail.value?.id) === String(id)) {
      detail.value.is_following = !wasFollowing
      detail.value.follower_count = Math.max(0, (detail.value.follower_count || 0) + (wasFollowing ? -1 : 1))
    }
    toast.success(wasFollowing ? tr('已取消追更') : tr('已追更，有新章节会通知你'))
  } catch (e) { toast.error(errMsg(e, tr('操作失败，稍后再试'))) }
  busyAct.value = ''
}
function load() { detail.value = null; route.params.id ? loadDetail(route.params.id) : loadList() }
watch(() => route.params.id, load)
function onVisible() {
  if (document.visibilityState !== 'visible') return
  if (route.params.id) loadDetail(route.params.id)
  else if (!loadingMore.value) loadList(true)
}
onMounted(() => { load(); document.addEventListener('visibilitychange', onVisible); window.addEventListener('zhiyu:net-recovered', onVisible) })
onUnmounted(() => { document.removeEventListener('visibilitychange', onVisible); window.removeEventListener('zhiyu:net-recovered', onVisible) })
</script>

<style scoped>
.box-page { padding: var(--page-pad-top) 32px 40px; max-width: 1060px; margin: 0 auto; box-sizing: border-box; }
.box-head { display: flex; align-items: center; gap: 10px; margin-bottom: var(--sp-4); }
.box-back { border: none; background: transparent; font-size: 18px; color: var(--text1); cursor: pointer; padding: 2px var(--sp-1); }
.box-title { margin: 0; font-size: 17px; font-weight: var(--fw-xbold); color: var(--text1); flex: 1; min-width: 0; overflow-wrap: anywhere; font-family: var(--font-display); }
.box-count { font-size: var(--fs-sm); color: var(--text2); }
.box-tip { text-align: center; padding: 28px 0; color: var(--text2); }
.list-bar { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
.new-btn { min-height: 40px; box-sizing: border-box; border: 1px solid var(--brand-1); background: var(--brand-1); color: #fff; border-radius: 999px; padding: 7px 18px; cursor: pointer; font-size: var(--fs-sm); font-family: inherit; margin-bottom: var(--sp-4); }
.stale-row { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; color: var(--danger, #b3402e); font-size: var(--fs-sm); margin-bottom: var(--sp-3); }
.seg { display: inline-flex; border: 1px solid var(--border); border-radius: 999px; padding: 3px; margin-bottom: var(--sp-4); }
.seg button { border: none; background: transparent; color: var(--text2); border-radius: 999px; padding: 6px 18px; cursor: pointer; font-size: var(--fs-sm); font-family: inherit; }
.seg button.on { background: var(--brand-1); color: #fff; }
.grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: 22px 18px; }
.card { display: flex; flex-direction: column; gap: 6px; background: none; border: none; cursor: pointer; text-align: left; font-family: inherit; padding: 0; }
.card :deep(.book-cover) { box-sizing: border-box; width: 100%; aspect-ratio: 3 / 4; height: auto; }
.card-meta { font-size: var(--fs-xs); color: var(--text2); }
.card-desc { font-size: var(--fs-sm); color: var(--text2); display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
.detail-head { display: flex; gap: 22px; margin-bottom: var(--sp-4); }
.detail-head :deep(.book-cover) { box-sizing: border-box; width: 130px; aspect-ratio: 3 / 4; height: auto; }
.detail-info { flex: 1; min-width: 0; }
.detail-meta { color: var(--text2); font-size: var(--fs-sm); margin: 4px 0; }
.detail-desc { color: var(--text1); line-height: 1.7; margin: 8px 0; }
.detail-acts { display: flex; gap: 8px; margin-top: 12px; flex-wrap: wrap; }
.detail-acts button { min-height: 40px; box-sizing: border-box; border: 1px solid var(--border); background: transparent; color: var(--text1); border-radius: 999px; padding: 7px 18px; cursor: pointer; font-size: var(--fs-sm); font-family: inherit; }
.detail-acts button.primary { background: var(--brand-1); border-color: var(--brand-1); color: #fff; }
.detail-acts button:disabled { opacity: .55; cursor: default; }
.more-row { display: flex; gap: 10px; align-items: center; justify-content: center; margin-top: 22px; flex-wrap: wrap; }
.more-btn { min-height: 40px; box-sizing: border-box; border: 1px solid var(--border); background: transparent; color: var(--text1); border-radius: 999px; padding: 8px 22px; cursor: pointer; font-size: var(--fs-sm); font-family: inherit; }
.more-btn:disabled { opacity: .55; cursor: default; }
.more-err { color: var(--danger, #b3402e); font-size: var(--fs-sm); }
.toc-title { font-family: var(--font-display); font-size: var(--fs-lg); color: var(--text1); margin: var(--sp-4) 0 var(--sp-2); }
.toc-row { display: flex; align-items: center; gap: 12px; width: 100%; padding: 10px var(--sp-1); min-height: 40px; background: none; border: none; border-bottom: 1px solid var(--border); cursor: pointer; text-align: left; font-family: inherit; box-sizing: border-box; }
.toc-more { display: block; margin: 12px auto 4px; min-height: 40px; padding: 9px 24px; border: 1px solid var(--border); border-radius: 999px; background: var(--card-bg); color: var(--text2); font-size: 13.5px; cursor: pointer; }
.toc-more:hover { color: var(--text1); }
.toc-no { color: var(--text2); font-size: var(--fs-sm); width: 28px; text-align: right; flex-shrink: 0; }
.toc-name { flex: 1; min-width: 0; color: var(--text1); font-size: var(--fs-base);
  display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; overflow-wrap: anywhere; }
.toc-tag { font-size: var(--fs-xs); color: var(--text2); border: 1px solid var(--border); border-radius: 999px; padding: 1px 8px; white-space: nowrap; }
.toc-done { color: var(--brand-1); border-color: var(--brand-1); }
.toc-row i { font-style: normal; color: var(--text2); }
.toc-row:disabled { cursor: default; opacity: .55; }
@media (max-width: 900px) { .box-page { padding-left: var(--sp-3); padding-right: var(--sp-3); } .detail-head :deep(.book-cover) { box-sizing: border-box; width: 96px; } }

/* mobile390-touch：返回/分段/详情操作钮手机上够大 */
@media (max-width: 768px) {
  .box-back { min-width: 44px; min-height: 44px; }
  .seg button { min-height: 40px; padding: 8px 20px; }
  .detail-acts button { min-height: 44px; padding: 10px 18px; }
}


/* 桌面宽屏放宽一档（2026-12-29）：1060 在 1920 只占半屏 */
@media (min-width: 1440px) { .box-page { max-width: 1300px; } }
@media (min-width: 1760px) { .box-page { max-width: 1500px; } }
</style>
