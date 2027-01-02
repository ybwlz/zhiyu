<!-- 通知中心（网页走查第四组 2026-12-26）：以前只有小面板、只看最近 30 条、
     没分类没批量，点赞收藏把要回的评论埋了只能全部已读。整页按类筛、
     勾选批量已读/删除、查看更多翻到底；面板只留速览+「查看全部」。 -->
<template>
  <div class="nt-page">
    <div class="nt-head">
      <button class="nt-back" type="button" :aria-label="$t('返回')" @click="$router.back()">←</button>
      <h1 class="nt-title">{{ $t('通知中心') }}</h1>
      <span v-if="unread > 0" class="nt-unread">{{cat === 'all' ? $t('{a} 条未读', { a: unread }) : $t('本类 {a} 条未读', { a: unread })}}</span>
      <button v-if="unread > 0" class="nt-act" type="button" :disabled="busy" @click="readAll">{{cat === 'all' ? $t('全部已读') : $t('本类全部已读')}}</button>
      <button v-if="items.length" class="nt-act" type="button" @click="toggleBatch">{{batch ? $t('取消批量') : $t('批量整理')}}</button>
    </div>
    <!-- 游客深链进来：通知是账号私事，给登录引导（同动态页），
         不发注定 401 的请求再假装「没加载出来」让人反复重试 -->
    <EmptyState v-if="!auth.isLogin" icon="bell" :title="$t('登录后查看通知')"
      :text="$t('点赞、评论、@提醒、合集更新这些，登录后会出现在这里')" :cta-text="$t('去登录')" @cta="goLogin" />
    <template v-else>
    <div class="nt-cats" role="tablist" :aria-label="$t('通知分类')">
      <button v-for="c in CATS" :key="c.key" type="button" role="tab"
        :aria-selected="cat === c.key" :class="{ on: cat === c.key }" @click="pickCat(c.key)">{{ $t(c.label) }}<span v-if="catUnread(c) > 0" class="nt-cat-badge">{{ catUnread(c) > 99 ? '99+' : catUnread(c) }}</span></button>
    </div>
    <div v-if="loading" class="nt-tip">{{ $t('加载中…') }}</div>
    <EmptyState v-else-if="loadError" icon="bell" :title="$t('通知没加载出来')"
      :text="$t('不是没有通知，是这次没拉到')" :cta-text="$t('重新加载')" @cta="load(true)" />
    <EmptyState v-else-if="!items.length" icon="bell"
      :title="cat === 'all' ? $t('暂无通知') : $t('这一类暂无通知')"
      :text="$t('点赞、评论、@提醒、合集更新这些会出现在这里')"
      :cta-text="emptyCta.label" @cta="router.push(emptyCta.to)" />
    <template v-else>
      <div v-if="refreshError" class="nt-refresh-err">{{ refreshError }}
        <button type="button" @click="load()">{{ $t('重试') }}</button></div>
      <div v-for="n in items" :key="n.id" class="nt-item" :class="{ unread: !n.is_read, picked: picked.has(n.id) }"
        role="button" tabindex="0" @click="onItem(n)" @keyup.enter.self="onItem(n)" @keydown.space.prevent.self="onItem(n)">
        <input v-if="batch" type="checkbox" class="nt-check" :checked="picked.has(n.id)"
          :aria-label="$t('勾选：{a}', { a: notiText(n) })" @click.stop="togglePick(n)" />
        <span class="nt-icon"><AppIcon :name="notiIcon(n.type)" /></span>
        <span class="nt-main">
          <span class="nt-text" :title="notiText(n)">{{ notiText(n) }}</span>
          <span v-if="expanded === n.id && notiDetail(n)" class="nt-detail">{{ notiDetail(n) }}</span>
        </span>
        <span v-if="!n.is_read" class="nt-dot" :aria-label="$t('未读')"></span>
        <span class="nt-time">{{ notiTime(n.created_at) }}</span>
        <button v-if="!batch" type="button" class="nt-del" :aria-label="$t('删除这条通知')"
          :disabled="busyId === n.id" @click.stop="delOne(n)">✕</button>
      </div>
      <div v-if="moreError" class="nt-more-err">{{ moreError }}
        <button type="button" @click="loadMore">{{ $t('重试') }}</button></div>
      <button v-else-if="hasMore" type="button" class="nt-more" :disabled="loadingMore" @click="loadMore">
        {{loadingMore ? $t('加载中…') : $t('查看更多')}}</button>
      <p v-else class="nt-end">{{ $t('就这些了') }}</p>
    </template>
    </template>
    <div v-if="batch" class="nt-bar">
      <span class="nt-bar-count">{{ $t('已勾 {a} 条', { a: picked.size }) }}</span>
      <button type="button" @click="pickAllSeen">{{ $t('全选看到的') }}</button>
      <button type="button" :disabled="!picked.size || busy" @click="markSelectedRead">{{ $t('标为已读') }}</button>
      <button type="button" class="danger" :disabled="!picked.size || busy" @click="deleteSelected">{{ $t('删除') }}</button>
    </div>
  </div>
</template>

<script setup>
import { t as tr } from '@/i18n/index.js'
import { ref, computed, onMounted, onBeforeUnmount } from 'vue'
import { useRouter } from 'vue-router'
import { confirmDialog } from '@/utils/confirm.js'
import toast from '@/utils/toast.js'
import api from '@/utils/api.js'
import EmptyState from '@/components/EmptyState.vue'
import AppIcon from '@/design/AppIcon.vue'
import { notiText, notiDetail, notiIcon, notiTime, notiTarget } from '@/utils/notiText.js'
import { humanError } from '@/utils/humanError.js'
import { useAuthStore } from '@/stores/auth.js'

const router = useRouter()
const auth = useAuthStore()
const goLogin = () => router.push({ path: '/login', query: { redirect: '/zhiyu/notifications' } })
const CATS = [
  { key: 'all', label: '全部', types: '' },
  { key: 'like', label: '点赞收藏', types: 'like,favorite' },
  { key: 'comment', label: '评论回复', types: 'comment,reply,mention' },
  { key: 'friend', label: '关注好友', types: 'friend_request,friend_accepted,follow' },
  { key: 'message', label: '私信', types: 'message' },
  { key: 'updates', label: '更新动态', types: 'series_update,doc_update,doc_cited,digest,import_done,import_failed' },
  { key: 'system', label: '系统', types: 'admin_notice,admin_coins,redeem' },
]
const PAGE = 30
const cat = ref('all')
const items = ref([])
const unread = ref(0)
// tab 徽标：后端 unread_by_type 全量口径，各类 types 分区不重叠，
// 六类徽标求和=全部未读，不双计；本地标已读/删除同步扣减
const unreadByType = ref({})
const catUnread = (c) => c.types
  ? c.types.split(',').reduce((sum, t) => sum + (unreadByType.value[t] || 0), 0)
  : Object.values(unreadByType.value).reduce((a, b) => a + b, 0)
function decUnread(n) {
  unread.value = Math.max(0, unread.value - 1)
  if (unreadByType.value[n.type]) unreadByType.value = { ...unreadByType.value, [n.type]: unreadByType.value[n.type] - 1 }
}
// 空态去处：没通知别留死胡同，按类指到能产生这类动态的地方
const emptyCta = computed(() => ({
  message: { label: tr('去消息看看'), to: '/zhiyu/messages' },
  friend: { label: tr('去找好友'), to: '/zhiyu/friends?tab=friends' },
  updates: { label: tr('去看看合集'), to: '/zhiyu/notes' },
  system: { label: tr('去设置看看'), to: '/zhiyu/settings' },
  like: { label: tr('去书房发一篇'), to: '/zhiyu/edit' },
  comment: { label: tr('去广场逛逛'), to: '/zhiyu/notes' },
}[cat.value] || { label: tr('去广场看看'), to: '/zhiyu/notes' }))
const hasMore = ref(false)
const loading = ref(true)
const loadingMore = ref(false)
const loadError = ref(false)
const moreError = ref('')
const busy = ref(false)
const busyId = ref(null)
const expanded = ref(null)
const batch = ref(false)
const picked = ref(new Set())
const refreshError = ref('')
const serverOffset = ref(0) // 已从服务器取走的条数；删已看的不该让下一页跳过没看的
let loadSeq = 0

async function fetchPage(offset) {
  const types = CATS.find(c => c.key === cat.value)?.types || ''
  const q = `?limit=${PAGE}&offset=${offset}` + (types ? `&types=${types}` : '')
  const r = await api.get('/notifications' + q)
  return r.data
}
async function load(reset = false) {
  if (!auth.isLogin) { loading.value = false; return }
  if (reset) { loading.value = true; loadError.value = false }
  const seq = ++loadSeq
  const catAt = cat.value
  try {
    const d = await fetchPage(0)
    if (seq !== loadSeq || catAt !== cat.value) return // 切分类了，旧响应不串
    items.value = d.list || []
    serverOffset.value = items.value.length
    unread.value = d.unread || 0
    if (d.unread_by_type) unreadByType.value = d.unread_by_type
    hasMore.value = !!d.has_more
    loadError.value = false
    moreError.value = ''
    refreshError.value = ''
  } catch (e) {
    if (seq !== loadSeq || catAt !== cat.value) return
    // 回前台刷新失败留旧列表明说，不整页翻成没加载出来
    if (items.value.length) refreshError.value = tr('刷新没成功，下面还是上次的通知。')
    else loadError.value = true
  }
  if (seq === loadSeq) loading.value = false
}
let loadMoreToken = 0
async function loadMore() {
  if (loadingMore.value) return
  const token = ++loadMoreToken
  loadingMore.value = true
  moreError.value = ''
  // 切分类后旧请求回来不许把别类的通知追加进新分类（同 load 守卫）
  const seq = loadSeq
  const catAt = cat.value
  try {
    const d = await fetchPage(serverOffset.value)
    if (seq !== loadSeq || catAt !== cat.value) return
    serverOffset.value += (d.list || []).length
    const seen = new Set(items.value.map(x => x.id))
    items.value = items.value.concat((d.list || []).filter(x => !seen.has(x.id)))
    unread.value = d.unread || 0
    if (d.unread_by_type) unreadByType.value = d.unread_by_type
    hasMore.value = !!d.has_more
  } catch (e) {
    if (seq === loadSeq && catAt === cat.value) moreError.value = tr('更多通知没加载出来，可以重试。')
  } finally {
    // 刷新/切分类让旧请求作废时也要复位，否则「查看更多」
    // 永久转圈点不动；只复位自己这一路（六走）
    if (token === loadMoreToken) loadingMore.value = false
  }
}
function pickCat(key) {
  if (cat.value === key) return
  cat.value = key
  picked.value = new Set()
  items.value = []
  hasMore.value = false
  serverOffset.value = 0
  expanded.value = null
  refreshError.value = ''
  moreError.value = ''
  loadMoreToken++
  loadingMore.value = false
  load(true)
}
async function readAll() {
  if (busy.value) return
  busy.value = true
  const catAt = cat.value
  try {
    // 分类页只标本类（types 范围），不连其他类/系统通知一起清；全部页旧口径
    const types = CATS.find(c => c.key === catAt)?.types || ''
    await api.post('/notifications/read', types ? { types: types.split(',') } : undefined)
    // 等待期间切了分类：眼前是新分类的列表，别把它们全标
    // 已读、未读数也别清新分类的（六走）
    if (catAt === cat.value) {
      items.value.forEach(n => (n.is_read = 1))
      unread.value = 0
    }
    if (types) { const m = { ...unreadByType.value }; types.split(',').forEach(t => (m[t] = 0)); unreadByType.value = m }
    else unreadByType.value = {}
    toast.success(types ? tr('本类全部标为已读了，其他类没动') : tr('全部标为已读了'))
  } catch (e) { toast.error(humanError(e, tr('全部已读没成功，通知还在，可以重试'))) }
  busy.value = false
}
async function delOne(n) {
  if (busyId.value) return
  busyId.value = n.id
  const catAt = cat.value
  try {
    await api.delete('/notifications/' + n.id)
    if (catAt === cat.value) {
      items.value = items.value.filter(x => x.id !== n.id)
      serverOffset.value = Math.max(0, serverOffset.value - 1)
    }
    if (!n.is_read) decUnread(n)
    if (catAt === cat.value && !items.value.length && hasMore.value) load(true)
  } catch (e) { toast.error(humanError(e, tr('这条通知没删掉，可以重试'))) }
  busyId.value = null
}
function toggleBatch() { batch.value = !batch.value; picked.value = new Set() }
function togglePick(n) {
  const s = new Set(picked.value)
  s.has(n.id) ? s.delete(n.id) : s.add(n.id)
  picked.value = s
}
function pickAllSeen() { picked.value = new Set(items.value.map(x => x.id)) }
async function markSelectedRead() {
  const ids = [...picked.value]
  if (!ids.length || busy.value) return
  busy.value = true
  try {
    const idSet = new Set(ids)
    const unreadPicked = items.value.filter(n => idSet.has(n.id) && !n.is_read).length
    await api.post('/notifications/read', { ids })
    // 只标这次真发出去的几条，等待期间新勾的不算（六走）
    items.value.forEach(n => { if (idSet.has(n.id) && !n.is_read) { n.is_read = 1; decUnread(n) } })
    toast.success(unreadPicked
      ? tr('已把 {a} 条标为已读，没勾的没动', { a: unreadPicked })
      : tr('勾选的本来就都是已读，没动其他通知'))
    toggleBatch()
  } catch (e) { toast.error(humanError(e, tr('标已读没成功，可以重试'))) }
  busy.value = false
}
async function deleteSelected() {
  const ids = [...picked.value]
  if (!ids.length || busy.value) return
  try {
    await confirmDialog(tr('删除勾选的 {a} 条通知？没勾的不会动。', { a: ids.length }), tr('删除通知'),
      { confirmButtonText: tr('删除'), cancelButtonText: tr('再想想'), type: 'warning' })
  } catch { return }
  busy.value = true
  try {
    const r = await api.post('/notifications/delete', { ids })
    const gone = new Set(ids)
    items.value.filter(n => gone.has(n.id) && !n.is_read).forEach(n => decUnread(n))
    const removedSeen = items.value.filter(n => gone.has(n.id)).length
    items.value = items.value.filter(n => !gone.has(n.id))
    serverOffset.value = Math.max(0, serverOffset.value - removedSeen)
    toast.success(tr('已删除 {a} 条通知', { a: r.data.deleted ?? ids.length }))
    toggleBatch()
    if (!items.value.length && hasMore.value) load(true)
  } catch (e) { toast.error(humanError(e, tr('删除没成功，通知还在，可以重试'))) }
  busy.value = false
}
const _itemBusy = new Set()
async function onItem(n) {
  if (batch.value) { togglePick(n); return }
  // 连点同一条：未读只扣一次、展开/收起不来回跳（六走）
  if (_itemBusy.has(n.id)) return
  _itemBusy.add(n.id)
  try {
    if (!n.is_read) {
      try { await api.post('/notifications/read', { id: n.id }); n.is_read = 1; decUnread(n) } catch (e) { /* 不挡跳转 */ }
    }
  } finally { _itemBusy.delete(n.id) }
  if (['digest', 'admin_notice', 'admin_coins', 'redeem'].includes(n.type)) {
    expanded.value = expanded.value === n.id ? null : n.id
    return
  }
  const target = notiTarget(n)
  if (target) router.push(target)
  // 笔记转私密/已删等失效：明说，不乱跳作者主页装没事
  else toast.warning(tr('这条通知对应的内容已经不在了，没法打开了'))
}
const onVis = () => { if (!document.hidden && !batch.value) load() }
onMounted(() => { if (auth.isLogin) load(true); else loading.value = false; document.addEventListener('visibilitychange', onVis); window.addEventListener('zhiyu:net-recovered', onVis) })
onBeforeUnmount(() => { document.removeEventListener('visibilitychange', onVis); window.removeEventListener('zhiyu:net-recovered', onVis) })
</script>

<style scoped>
.nt-page { padding: var(--page-pad-top) 32px 40px; max-width: 860px; margin: 0 auto; box-sizing: border-box; }
.nt-head { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.nt-back { border: none; background: transparent; font-size: 18px; color: var(--text1); cursor: pointer; padding: 2px var(--sp-1); min-width: 40px; min-height: 40px; }
.nt-title { margin: 0; font-size: 17px; font-weight: var(--fw-xbold); color: var(--text1); }
.nt-unread { font-size: var(--fs-sm); color: var(--brand-1); font-weight: var(--fw-bold); }
.nt-act { margin-left: auto; min-height: 40px; border: 1px solid var(--border); background: transparent; color: var(--text1); border-radius: 999px; padding: 5px 14px; cursor: pointer; font-size: var(--fs-sm); }
.nt-act + .nt-act { margin-left: 0; }
.nt-act:disabled { opacity: .5; cursor: default; }
.nt-cats { display: flex; gap: 6px; overflow-x: auto; padding: 10px 0 4px; scrollbar-width: none; }
.nt-cats::-webkit-scrollbar { display: none; }
.nt-cats button { flex: none; min-height: 40px; border: 1px solid var(--border); background: transparent; color: var(--text2); border-radius: 999px; padding: 6px 13px; cursor: pointer; font-size: var(--fs-sm); }
.nt-cat-badge { display: inline-block; margin-left: 6px; min-width: 18px; padding: 0 5px; border-radius: 999px; background: var(--brand-1); color: #fff; font-size: 11px; font-weight: var(--fw-bold); line-height: 18px; text-align: center; box-sizing: border-box; vertical-align: 1px; }
.nt-cats button.on .nt-cat-badge { background: #fff; color: var(--brand-1); }
.nt-cats button.on { background: var(--brand-1); border-color: var(--brand-1); color: #fff; font-weight: var(--fw-bold); }
.nt-tip { text-align: center; padding: 28px 0; color: var(--text2); }
.nt-item { display: flex; align-items: flex-start; gap: 9px; padding: 10px var(--sp-1); border-bottom: 1px solid var(--border); cursor: pointer; box-sizing: border-box; }
.nt-item:hover { background: color-mix(in srgb, var(--brand-1) 4%, transparent); }
.nt-item.picked { background: color-mix(in srgb, var(--brand-1) 8%, transparent); }
.nt-check { width: 18px; height: 18px; margin-top: 2px; accent-color: var(--brand-1); flex: none; }
.nt-icon { color: var(--brand-1); flex: none; margin-top: 1px; }
.nt-main { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 4px; }
.nt-text { font-size: var(--fs-md); color: var(--text1); line-height: 1.5; overflow-wrap: anywhere; }
.nt-item.unread .nt-text { font-weight: var(--fw-bold); }
.nt-detail { font-size: var(--fs-sm); color: var(--text2); line-height: 1.6; white-space: pre-wrap; overflow-wrap: anywhere; }
.nt-dot { width: 8px; height: 8px; border-radius: 50%; background: var(--brand-1); flex: none; margin-top: 8px; }
.nt-time { font-size: var(--fs-xs); color: var(--text2); flex: none; margin-top: 3px; }
.nt-del { border: none; background: transparent; color: var(--text2); cursor: pointer; padding: 2px 6px; flex: none; min-width: 40px; min-height: 40px; margin: -8px -6px -8px 0; }
.nt-del:hover { color: #cf3a3a; }
.nt-refresh-err { margin: 8px 0 2px; padding: 9px 12px; border-radius: 10px; font-size: var(--fs-sm); color: var(--text1);
  background: color-mix(in srgb, #cf3a3a 10%, transparent); border: 1px solid color-mix(in srgb, #cf3a3a 30%, transparent); }
.nt-refresh-err button { border: none; background: transparent; color: var(--brand-1); font-weight: var(--fw-bold); cursor: pointer; padding: 0 2px; }
.nt-more { display: block; margin: 12px auto 0; min-height: 40px; border: 1px solid var(--border); background: transparent; color: var(--text1); border-radius: 999px; padding: 8px 22px; cursor: pointer; font-size: var(--fs-sm); }
.nt-more-err { text-align: center; padding: 18px 0; color: var(--text2); font-size: var(--fs-sm); }
.nt-more-err button { border: none; background: transparent; color: var(--brand-1); cursor: pointer; font-weight: var(--fw-bold); }
.nt-end { text-align: center; color: var(--text2); font-size: var(--fs-sm); padding: 12px 0 0; }
.nt-bar { position: fixed; left: 50%; transform: translateX(-50%); bottom: 18px; z-index: 40; display: flex; align-items: center; gap: 8px; flex-wrap: wrap; justify-content: center; max-width: calc(100vw - 24px); background: var(--bg-soft, var(--bg)); border: 1px solid var(--border); border-radius: 999px; padding: 8px 14px; box-shadow: 0 8px 28px rgba(0,0,0,.18); box-sizing: border-box; }
.nt-bar-count { font-size: var(--fs-sm); color: var(--text1); font-weight: var(--fw-bold); }
.nt-bar button { min-height: 40px; border: 1px solid var(--border); background: transparent; color: var(--text1); border-radius: 999px; padding: 6px 14px; cursor: pointer; font-size: var(--fs-sm); }
.nt-bar button.danger { color: #cf3a3a; }
.nt-bar button:disabled { opacity: .45; cursor: default; }
@media (max-width: 900px) { .nt-page { padding-left: var(--sp-3); padding-right: var(--sp-3); } .nt-time { font-size: 11px; } }
</style>
