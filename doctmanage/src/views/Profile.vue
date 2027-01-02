<script setup>
import { ref, onMounted, onUnmounted, computed, watch } from 'vue'
import { t as tr } from '@/i18n/index.js'
import { useRoute, useRouter } from 'vue-router'
import api from '@/utils/api.js'
import { toast } from '@/utils/toast.js'
import { confirmDialog } from '@/utils/confirm.js'
import { humanError } from '@/utils/humanError.js'
import { useAuthStore } from '@/stores/auth.js'
import AvatarCrop from '@/components/AvatarCrop.vue'
import BookCover from '@/components/BookCover.vue'
import AppIcon from '@/design/AppIcon.vue'
import { aiTaskTitle, registerAiTask, showListPipeline, listPipelinePayload } from '@/utils/webPipeline.js'
import { seriesMeta } from '@/utils/webSync2.js'
import { mergeSeriesPage } from '@/utils/webExportSeries.js'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

// 路由参数是对外 key（public_id）；旧数字 id / 用户名链接不再兼容（要新的，不做旧链接解析）
const resolvedId = ref(null)
const uid = computed(() => resolvedId.value)
const isMe = computed(() => auth.isLogin && auth.user?.id === uid.value)
// 注销/主页未公开：后端下发 cancelled / profile_private，前端必须认——
// 不摆注定失败的关注/好友/消息按钮，热力与 tab 不装假空态，明说状态。
const profileRestricted = computed(() => !isMe.value && !!(profile.value?.cancelled || profile.value?.profile_private || profile.value?.restricted))
// 顶栏撤掉后：自己主页的汉堡放进封面右上角（仅手机端显示），点开全局「我的菜单」抽屉（MyMenu 监听此事件）
const openProfileDrawer = () => window.dispatchEvent(new CustomEvent('zhiyu:open-profile-drawer'))
const profile = ref(null)
const PROFILE_TABS = ['notes', 'series', 'favorites', 'likes', 'mine', 'feed']
const tabFromQuery = () => PROFILE_TABS.includes(route.query.tab) ? route.query.tab : 'notes'
const tab = ref(tabFromQuery())
const noteQuery = ref('')   // 本页笔记搜索
// 笔记 tab 视图切换：grid（封面文件夹格子，默认）/ list（逐条行）；记住选择
const notesView = ref(localStorage.getItem('zhiyu_profile_notes_view') || 'grid')
const setNotesView = (v) => {
  notesView.value = v
  try { localStorage.setItem('zhiyu_profile_notes_view', v) } catch (e) { /* 忽略 */ }
}
const filteredNotes = computed(() => {
  const list = lists.value[tab.value] || []
  const q = noteQuery.value.trim().toLowerCase()
  return q ? list.filter(n => (n.title || '').toLowerCase().includes(q)
    || (n.excerpt || '').toLowerCase().includes(q)) : list
})
const lists = ref({ notes: [], favorites: [], likes: [], mine: [], feed: [] })
// 各 tab 加载失败单独记：失败不许吞成空数组装「0 篇/这里还空空的」，
// tab 计数失败时不摆假 0，空态改明说没加载出来+重试（合集 tab 同口径）
const tabErrors = ref({})

// ── 「笔记」tab（仅自己主页）：不逐条列全部笔记（那是书房的事），改成封面文件夹格子 ──
//    每个文件夹一张封面（取该夹第一篇有封面的笔记，没有就按夹名生成），点开进书房对应文件夹。
//    再加「全部笔记」一格；未分类（folder_id 为空的笔记）有剩余才再加一格，没有就不占位。
const flatFolders = (nodes, depth = 0) => {
  const out = []
  for (const n of nodes || []) {
    out.push({ id: n.id, name: n.name, depth })
    out.push(...flatFolders(n.children, depth + 1))
  }
  return out
}
const folderTiles = computed(() => {
  if (!isMe.value) return null
  const mine = lists.value.mine || []
  const byFolder = {}
  let unfiled = 0
  for (const n of mine) {
    if (n.folder_id) {
      if (!byFolder[n.folder_id]) byFolder[n.folder_id] = []
      byFolder[n.folder_id].push(n)
    } else unfiled++
  }
  const tiles = flatFolders(folders.value).map((f) => {
    const notes = byFolder[f.id] || []
    const withCover = notes.find((n) => n.cover)
    return {
      key: 'f' + f.id, name: f.name, count: notes.length,
      cover: withCover ? withCover.cover : null,
      // 生成封面用的标题：夹名；type 传夹名，BookCover 按它配色
      doc: { title: f.name, type: f.name, cover: withCover ? withCover.cover : null },
      go: '/zhiyu/admin?folder=f' + f.id,
    }
  })
  // 未分类 = 从没分过文件夹的笔记（folder_id 为空）；一本都没有就不占位
  if (unfiled > 0) {
    tiles.push({
      key: 'root', name: tr('未分类'), count: unfiled,
      cover: null, doc: { title: tr('未分类'), type: tr('未分类'), cover: null },
      go: '/zhiyu/admin?folder=root',
    })
  }
  tiles.unshift({
    key: 'all', name: tr('全部笔记'), count: mine.length,
    cover: (mine.find((n) => n.cover) || {}).cover || null,
    doc: { title: tr('全部笔记'), type: tr('全部笔记'), cover: (mine.find((n) => n.cover) || {}).cover || null },
    go: '/zhiyu/admin',
  })
  return tiles
})

// 摘要：正文首行（接口只回 excerpt 前 200 字，不回全文）
const firstLine = (n) => {
  const raw = (n.excerpt || n.content || '').replace(/\r/g, '')
  for (const line of raw.split('\n')) {
    const t = line.replace(/[#>*`~|\-]/g, '').replace(/\[([^\]]*)\]\([^)]*\)/g, '$1').trim()
    if (t) return t.length > 60 ? t.slice(0, 60) + '…' : t
  }
  return ''
}
const fmtDate = (s) => {
  if (!s) return ''
  const d = String(s).slice(0, 10)
  const now = new Date()
  const y = now.getFullYear() + '-' + String(now.getMonth() + 1).padStart(2, '0') + '-' + String(now.getDate()).padStart(2, '0')
  if (d === y) return tr('今天')
  return tr('{m}月{d}日', { m: Number(d.slice(5, 7)), d: Number(d.slice(8, 10)) })
}
const loading = ref(true)
const notFound = ref(false)
const loadFailed = ref(false)

// ── 抽屉菜单已移到全局组件 MyMenu（App.vue 挂载，侧栏汉堡开）──

// ── 阅读热力图（/api/user/heatmap，90 天逐日秒数；他人主页传 ?uid= 看 TA 的）──
//    MeStats 的口径原样复用（分钟分档 lv0–4），这里按周排成 GitHub 式月历。
const heatRaw = ref([])
const heatError = ref(false)
const loadHeat = async () => {
  if (!auth.isLogin) return // 热力图接口要登录，游客不发注定 401 的请求
  const forUid = uid.value
  try {
    const h = await api.get('/user/heatmap', { params: { uid: forUid } })
    if (uid.value !== forUid) return
    heatRaw.value = h.data?.data || []
    heatError.value = false
  } catch (e) { if (uid.value === forUid) heatError.value = true }
}
const heatDays = computed(() => {
  const map = {}
  heatRaw.value.forEach((x) => { map[x.date] = x.seconds || 0 })
  const out = []
  const today = new Date()
  for (let i = 89; i >= 0; i--) {
    const d = new Date(today)
    d.setDate(d.getDate() - i)
    const key = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
    const minutes = Math.round((map[key] || 0) / 60)
    let level = 0
    if (minutes > 0) level = 1
    if (minutes >= 10) level = 2
    if (minutes >= 30) level = 3
    if (minutes >= 60) level = 4
    out.push({ date: key, minutes, level })
  }
  return out
})
// 按周分列（周日开头）：第一列前面按星期几补空位；列头月份标签只在月份变化处出现
const heatWeeks = computed(() => {
  const days = heatDays.value
  if (!days.length) return { weeks: [], labels: [] }
  const firstDow = new Date(days[0].date + 'T00:00:00').getDay()
  const cells = [...Array(firstDow).fill(null), ...days]
  const weeks = []
  for (let i = 0; i < cells.length; i += 7) weeks.push(cells.slice(i, i + 7))
  const labels = weeks.map((w, i) => {
    if (i === 0) return ''
    const first = w.find((c) => c)
    if (!first) return ''
    const d = new Date(first.date + 'T00:00:00')
    const prev = weeks[i - 1].find((c) => c)
    const pd = prev ? new Date(prev.date + 'T00:00:00') : null
    return pd && pd.getMonth() === d.getMonth() ? '' : tr('{m}月', { m: d.getMonth() + 1 })
  })
  return { weeks, labels }
})
const heatActiveDays = computed(() => heatDays.value.filter((d) => d.minutes > 0).length)
const heatTotalMinutes = computed(() => heatDays.value.reduce((a, d) => a + d.minutes, 0))
// 热力图悬停提示：鼠标划过格子立刻显示日期 + 当天阅读分钟（代替系统 title，出现更快、样式统一）；点按也显示，方便触屏
const heatCard = ref(null)
const heatTip = ref(null)
const fmtHeatDate = (key) => {
  const [, m, d] = key.split('-')
  return tr('{p1}月{p2}日', { p1: parseInt(m, 10), p2: parseInt(d, 10) })
}
const showHeatTip = (e, d) => {
  const card = heatCard.value
  const el = e.currentTarget
  if (!card || !el) return
  const cr = card.getBoundingClientRect()
  const r = el.getBoundingClientRect()
  const x = Math.max(56, Math.min(cr.width - 56, r.left - cr.left + r.width / 2))
  heatTip.value = { x, y: r.top - cr.top - 8, text: tr('{p1} · {p2}', { p1: fmtHeatDate(d.date), p2: d.minutes > 0 ? tr('阅读 ') + d.minutes + tr(' 分钟') : tr('未阅读') }) }
}

// 统计数字点开关注/粉丝独立列表页
const goFollows = (tab) => {
  const k = profile.value?.public_id || uid.value
  router.push('/zhiyu/follows?user=' + encodeURIComponent(k) + '&tab=' + tab)
}
// 点「笔记」统计滑到下方笔记区
const scrollToTabs = () => {
  const el = document.querySelector('.tabs-row')
  if (el) el.scrollIntoView({ behavior: 'smooth', block: 'start' })
}

// ── 成就徽章（P2-27）：打开“我的”时惰性结算；newly 只含本次新达成的档位，弹一次轻提示
const achievements = ref([])
const achError = ref(false)
const earnedTiers = ref(0)
const totalTiers = ref(0)
const expandedBadge = ref(null)
// 成就一个没获得时收起成一行（不摆整墙灰卡），点「看看有哪些」才展开
const achExpanded = ref(false)
const loadAchievements = async () => {
  const forUid = uid.value
  try {
    const r = await api.get('/achievements')
    if (uid.value !== forUid) return // 已切人，旧成就别落到新主页
    achievements.value = r.data?.achievements || []
    earnedTiers.value = r.data?.earned_tiers ?? 0
    totalTiers.value = r.data?.total_tiers ?? 0
    const newly = r.data?.newly || []
    if (newly.length) {
      toast.success(tr('获得新徽章：') + newly.map(n => tr(n.name) + '·' + tr(n.label)).join('、'))
    }
    achError.value = false
  } catch (e) { if (uid.value === forUid) achError.value = true }
}

// 我的枢纽计数：笔记（profile 已有 total_notes/public_notes）、文件夹数、连续复习天数
// —— 均来自已有接口，不新增后端；任一失败就只显示能拿到的一段，不编数据
const folderCount = ref(null)
const folders = ref([]) // 文件夹树（/folders），供「笔记」tab 的封面文件夹格子用
const streak = ref(null)
const notesCount = computed(() => profile.value?.total_notes ?? profile.value?.public_notes ?? 0)
const loadHubCounts = async () => {
  const forUid = uid.value
  try {
    const r = await api.get('/folders')
    if (uid.value !== forUid) return
    folders.value = Array.isArray(r.data) ? r.data : []
    const countNodes = (nodes) => (nodes || []).reduce((s, n) => s + 1 + countNodes(n.children), 0)
    folderCount.value = countNodes(r.data)
  } catch (e) { /* 忽略：不显示文件夹数 */ }
  try {
    const r = await api.get('/review/stats')
    if (uid.value !== forUid) return
    streak.value = r.data.streak ?? null
  } catch (e) { /* 忽略：不显示连续天数 */ }
}

const loadProfile = async () => {
  const forKey = route.params.key
  loading.value = true
  notFound.value = false
  loadFailed.value = false
  try {
    if (uid.value == null) {
      const key = route.params.key
      if (!key) { notFound.value = true; loading.value = false; return }
      const kr = await api.get('/users/by-key/' + encodeURIComponent(key))
      if (route.params.key !== forKey) return // 快速切人：旧主页解析结果不盖新用户
      resolvedId.value = kr.data.id
    }
    const res = await api.get('/users/' + uid.value)
    if (route.params.key !== forKey) return
    profile.value = res.data
    // ?tab=mine 只有自己主页有，别人/游客直达回笔记栏
    if (tab.value === 'mine' && !isMe.value) tab.value = 'notes'
    if (profileRestricted.value) { loading.value = false; return }
    // 预加载所有标签页列表，标签计数初始即为真实值（否则点赞/收藏等初始显示 0）
    const tabs = ['notes', 'favorites', 'likes', 'feed']
    if (isMe.value) tabs.push('mine')
    await Promise.all([...tabs.map(loadTab), loadSeries(true)])
    if (isMe.value) loadHubCounts()
    if (isMe.value) loadAchievements()
    loadHeat()
  } catch (e) {
    if (route.params.key !== forKey) return
    // 404 是真不存在；其余（断网/服务器抖）是没加载出来——以前混成一句
    // 「用户不存在或加载失败」光秃秃挂着，没重试没返回，人只能干瞪眼。
    if (e.response?.status === 404) notFound.value = true
    else loadFailed.value = true
  }
  loading.value = false
}

const loadTab = async (t) => {
  const forUid = uid.value
  const map = {
    notes: `/users/${uid.value}/notes?scope=public`,
    favorites: `/users/${uid.value}/favorites`,
    likes: `/users/${uid.value}/likes`,
    mine: `/users/${uid.value}/notes?scope=mine`,
    feed: `/feed?user_id=${uid.value}`,
  }
  try {
    const res = await api.get(map[t])
    if (uid.value !== forUid) return // 已切到别人主页，旧列表不盖新用户
    lists.value[t] = Array.isArray(res.data) ? res.data : (res.data?.items || [])
    tabErrors.value = { ...tabErrors.value, [t]: '' }
  } catch (e) {
    if (uid.value !== forUid) return
    // 已显示的旧列表留着；没旧数据才记失败明说，不装空
    if (!lists.value[t]?.length) tabErrors.value = { ...tabErrors.value, [t]: tr('没加载出来，内容还在，重新加载看看。') }
  }
}

// ── 合集 tab（2026-12-26）：接后端按作者过滤 /series?author_id=，
     //    隐私后端真拦截（看别人只回公开未隐藏、本人回自己的全部）。
     //    计数用接口 total 不用已加载条数；失败明说可重试、不装空，
     //    刷新失败时已显示的合集留着。 ──
const seriesItems = ref([])
const seriesTotal = ref(null) // null = 还没拿到，不摆假 0
const seriesPage = ref(1)
const seriesHasMore = ref(false)
const seriesLoading = ref(false)
const seriesError = ref('')
const seriesMoreError = ref('')
const seriesRetryReset = ref(true) // moreError 的重试是刷新第一页还是续加载下一页
let seriesSeq = 0
const loadSeries = async (reset = false) => {
  if (uid.value == null) return
  const seq = ++seriesSeq
  const forUid = uid.value
  const page = reset ? 1 : seriesPage.value + 1
  seriesLoading.value = true
  if (reset) seriesError.value = ''
  seriesMoreError.value = ''
  try {
    const res = await api.get('/series', { params: { author_id: forUid, limit: 20, page } })
    if (seq !== seriesSeq || uid.value !== forUid) return
    const d = res.data?.data || {}
    seriesItems.value = reset ? (d.items || []) : mergeSeriesPage(seriesItems.value, d.items || [])
    seriesTotal.value = d.total ?? seriesItems.value.length
    seriesHasMore.value = !!d.has_more
    seriesPage.value = page
  } catch (e) {
    if (seq !== seriesSeq || uid.value !== forUid) return
    if (reset && !seriesItems.value.length) {
      seriesError.value = tr('可能是网络不通，合集还在，重新加载看看。')
    } else if (reset) {
      seriesMoreError.value = tr('合集没刷新出来，已显示的还在，可以重试')
      seriesRetryReset.value = true
    } else {
      seriesMoreError.value = tr('更多合集没加载出来，已显示的还在，可以重试')
      seriesRetryReset.value = false
    }
  }
  if (seq === seriesSeq) seriesLoading.value = false
}
const resetSeries = () => {
  seriesSeq++
  seriesItems.value = []
  seriesTotal.value = null
  seriesPage.value = 1
  seriesHasMore.value = false
  seriesLoading.value = false
  seriesError.value = ''
  seriesMoreError.value = ''
}

const switchTab = (t, pushUrl = true) => {
  tab.value = t
  // tab 进 URL：刷新/分享/返回都回到这一栏，不每次掉回笔记
  if (pushUrl && route.query.tab !== t) {
    router.push({ path: route.path, query: { ...route.query, tab: t } })
  }
  if (t === 'series') loadSeries(true)
  else loadTab(t)
}
const feedIcon = (f) => ({ doc: 'doc', like: 'like', favorite: 'star', comment: 'chat', user: 'user' }[f.type] || 'sparkles')
const feedText = (f) => {
  const docRef = f.doc_title ? `《${String(f.doc_title).slice(0, 16)}》` : ''
  return { doc: tr('发布了笔记 {p1}', { p1: docRef }), like: tr('点赞了笔记 {p1}', { p1: docRef }), favorite: tr('收藏了笔记 {p1}', { p1: docRef }), comment: tr('评论了笔记 {p1}', { p1: docRef }), user: tr('加入了知屿') }[f.type] || ''
}
const openNote = (id) => router.push('/zhiyu/notes/' + id)

// 我的列表流水线入口：自己私密也给、别人私密不给（showListPipeline 判），
// 游客点先登录；明确点才建 ai/tasks，产物待确认进任务中心不自动入库
const pipelineBusy = ref('')
async function startListPipeline(n, target) {
  if (!auth.isLogin) { toast.warning(tr('请先登录')); router.push({ path: '/login', query: { redirect: route.fullPath } }); return }
  if (pipelineBusy.value) return
  const payload = listPipelinePayload(n, target)
  if (!payload) return
  pipelineBusy.value = n.id + ':' + target
  try {
    const r = await api.post('/ai/tasks', payload)
    const taskId = r.data?.data?.task_id
    if (!taskId) throw new Error(tr('任务没建起来'))
    registerAiTask({
      taskId, kind: 'pipeline', target,
      title: aiTaskTitle('pipeline', target, n.title),
      status: r.data.data.status || 'pending',
      params: payload, savedItems: [],
      at: new Date().toLocaleString('zh-CN', { hour12: false }),
    })
    toast.success(tr('已开始，去任务中心看进度'))
    router.push('/zhiyu/tasks')
  } catch (e) {
    toast.error(humanError(e, tr('没建起来，稍后再试')))
  }
  pipelineBusy.value = ''
}

// ── 单向关注 / 消息 ──
const followBusy = ref(false)
const toggleFollow = async () => {
  if (profileRestricted.value) return
  if (!auth.isLogin) { toast.warning(tr('登录后就能关注了')); router.push({ path: '/login', query: { redirect: route.fullPath } }); return }
  if (followBusy.value) return // 开关式接口，连点两次等于没关注
  const forUid = uid.value // 确认框开着时切人，目标不能跟着换
  // 取关先确认并点名（与广场/关注列表同口径）
  if (profile.value?.is_following) {
    try {
      await confirmDialog(tr('确定取消关注「{a}」吗？', { a: profile.value.nickname || profile.value.username || '' }), tr('取消关注'),
        { confirmButtonText: tr('取消关注'), cancelButtonText: tr('再想想'), type: 'warning' })
    } catch (e) { return }
  }
  if (uid.value !== forUid) return
  followBusy.value = true
  try {
    const res = await api.post('/follows/toggle', { user_id: forUid })
    if (uid.value === forUid && profile.value) {
      profile.value.is_following = res.data.following
      profile.value.followers_count = res.data.followers_count
    }
  } catch (e) { toast.error(humanError(e, tr('操作失败'))) }
  followBusy.value = false
}
const friendBusy = ref(false)
const requestFriend = async () => {
  if (profileRestricted.value) return
  if (!auth.isLogin) { toast.warning(tr('登录后就能加好友了')); router.push({ path: '/login', query: { redirect: route.fullPath } }); return }
  if (friendBusy.value) return // 防连点重复发申请
  friendBusy.value = true
  const forUid = uid.value
  try {
    const res = await api.post('/friends/request', { user_id: forUid })
    if (uid.value === forUid && profile.value) profile.value.friend_state = res.data?.auto_accepted ? 'accepted' : 'outgoing'
    toast.success(res.data?.auto_accepted ? tr('对方也申请了你，已成为好友') : tr('好友申请已发送'))
  } catch (e) {
    // 409（已申请/已是好友）后端带当前状态，同步按钮，别停在「+ 加好友」让人反复点
    if (e.response?.data?.friend_state && uid.value === forUid && profile.value) profile.value.friend_state = e.response.data.friend_state
    toast.error(humanError(e, tr('申请没发出去，请重试')))
  } finally { friendBusy.value = false }
}
const openChat = () => {
  if (profileRestricted.value) return
  if (!auth.isLogin) { toast.warning(tr('登录后就能发消息了')); router.push({ path: '/login', query: { redirect: route.fullPath } }); return }
  router.push('/zhiyu/messages?with=' + (profile.value.public_id || uid.value))
}

const onAvatarChange = (e) => {
  const file = e.target.files && e.target.files[0]
  if (!file) return
  cropFile.value = file
  cropVisible.value = true
  e.target.value = ''
}
const cropVisible = ref(false)
const cropFile = ref(null)
const viewAvatar = ref(false)
const onCropDone = async (file) => {
  cropVisible.value = false
  const forUid = uid.value
  try {
    const res = await auth.uploadAvatar(file)
    if (uid.value !== forUid || !profile.value) return // 切人后别把自己头像写进他人主页
    profile.value.avatar = res.avatar
    toast.success(tr('头像已更新'))
  } catch (err) { toast.error(humanError(err, tr('上传失败'))) }
}

const onCoverChange = async (e) => {
  const file = e.target.files[0]
  if (!file) return
  try {
    const fd = new FormData()
    fd.append('cover', file)
    const res = await api.post('/user/cover', fd)
    profile.value.cover = res.data.cover
    if (auth.user) { auth.user.cover = res.data.cover; localStorage.setItem('kb_user', JSON.stringify(auth.user)) }
    loadCovers()
    toast.success(tr('背景已更新'))
  } catch (err) { toast.error(humanError(err, tr('上传失败'))) }
  e.target.value = ''
}

const fmtSeconds = (s) => {
  if (!s) return tr('0 分钟')
  return Math.floor(s / 60) + tr(' 分钟')
}
// 加入年月：'2026-08-01 12:00:00' → '2026年8月'
const joinYear = (ts) => {
  if (!ts) return ''
  const m = String(ts).slice(0, 7).split('-')
  return m.length === 2 ? tr('{y}年{m}月', { y: m[0], m: Number(m[1]) }) : ''
}

const goSettings = () => { router.push('/zhiyu/settings') }
const PRESETS = [
  { name: '初始', cover: null },
  { name: '晴空', cover: '/uploads/presets/preset_1.png' },
  { name: '梦境', cover: '/uploads/presets/preset_2.png' },
  { name: '晨风', cover: '/uploads/presets/preset_3.png' },
  { name: '蜜语', cover: '/uploads/presets/preset_4.png' },
  { name: '海盐', cover: '/uploads/presets/preset_5.png' },
  { name: '云白', cover: '/uploads/presets/preset_6.png' },
  { name: '落樱', cover: '/uploads/presets/preset_7.png' },
  { name: '糖霜', cover: '/uploads/presets/preset_8.png' },
  { name: '雾蓝', cover: '/uploads/presets/preset_9.png' },
]
const bgOpen = ref(false)
const coverList = ref([])
const loadCovers = async () => {
  try { const res = await api.get('/user/covers'); coverList.value = res.data.covers || [] } catch (e) { /* 忽略 */ }
}
const applyCover = async (cover) => {
  try {
    await api.post('/user/cover/apply', { cover })
    profile.value.cover = cover
    if (auth.user) { auth.user.cover = cover; localStorage.setItem('kb_user', JSON.stringify(auth.user)) }
    loadCovers()
    toast.success(tr('背景已应用'))
  } catch (e) { toast.error(humanError(e, tr('应用失败'))) }
}
const resetCover = async () => {
  try {
    await api.post('/user/cover/reset')
    profile.value.cover = null
    if (auth.user) { auth.user.cover = null; localStorage.setItem('kb_user', JSON.stringify(auth.user)) }
    loadCovers()
    toast.success(tr('已恢复初始背景'))
  } catch (e) { toast.error(tr('恢复失败')) }
}
const copyId = async () => {
  const id = String(profile.value?.username || uid.value)
  try { await navigator.clipboard.writeText(id) } catch (e) {
    const ta = document.createElement('textarea')
    ta.value = id
    document.body.appendChild(ta)
    ta.select()
    document.execCommand('copy')
    document.body.removeChild(ta)
  }
  toast.success(tr('我的 ID 已复制: ') + id)
}

const onVisibleSeries = () => {
  if (document.visibilityState === 'visible' && tab.value === 'series') loadSeries(true)
}
onMounted(() => {
  loadProfile()
  document.addEventListener('visibilitychange', onVisibleSeries)
})
onUnmounted(() => document.removeEventListener('visibilitychange', onVisibleSeries))

// 同一组件内路由参数变化（user/xxx -> user/yyy）时重新加载，否则页面停留旧用户数据
watch(() => route.params.key, () => {
  resolvedId.value = null
  folderCount.value = null
  folders.value = []
  streak.value = null
  tab.value = tabFromQuery()
  noteQuery.value = ''
  // 切用户全清：旧列表/热力/成就留着会在新主页冒充新用户的数据
  profile.value = null
  lists.value = { notes: [], favorites: [], likes: [], mine: [], feed: [] }
  tabErrors.value = {}
  heatRaw.value = []
  heatError.value = false
  heatTip.value = null
  achievements.value = []
  achError.value = false
  earnedTiers.value = 0
  totalTiers.value = 0
  expandedBadge.value = null
  bgOpen.value = false
  viewAvatar.value = false
  cropVisible.value = false
  cropFile.value = null
  resetSeries()
  loading.value = true
  loadProfile()
})
// 返回/前进键改 query.tab 时跟上（switchTab 自己 push 的那次 tab 已一致，不重复拉）
watch(() => route.query.tab, (t) => {
  const next = PROFILE_TABS.includes(t) ? t : 'notes'
  if (next !== tab.value && !(next === 'mine' && !isMe.value)) switchTab(next, false)
})
</script>

<template>
  <div class="profile-page">
    <div v-if="loading" class="center">{{ $t('加载中…') }}</div>
    <div v-else-if="loadFailed" class="center profile-state">
      <p class="ps-title">{{ $t('主页没加载出来') }}</p>
      <p class="ps-desc">{{ $t('可能是网络不通，这个人还在，重新加载看看。') }}</p>
      <div class="ps-acts">
        <button type="button" class="ps-btn primary" @click="loadProfile">{{ $t('重新加载') }}</button>
        <button type="button" class="ps-btn" @click="$router.back()">{{ $t('返回') }}</button>
      </div>
    </div>
    <div v-else-if="notFound || !profile" class="center profile-state">
      <p class="ps-title">{{ $t('用户不存在') }}</p>
      <p class="ps-desc">{{ $t('这个主页可能已被删除，或者链接写错了。') }}</p>
      <div class="ps-acts">
        <button type="button" class="ps-btn primary" @click="$router.push('/zhiyu/notes')">{{ $t('去广场看看') }}</button>
        <button type="button" class="ps-btn" @click="$router.back()">{{ $t('返回') }}</button>
      </div>
    </div>

    <div v-else>
    <!-- 全幅头：背景整张铺满到边缘（暖纸底上的暖色渐变/封面图），不再是浮着的白卡片；
         「我的菜单」汉堡已移到侧栏知屿 logo 右侧（全局，MyMenu 组件），头区不再放汉堡；
         统计数字点开关注/粉丝独立列表页 -->
    <div class="profile-hero" :class="{ 'is-me': isMe, 'has-cover': !!profile.cover }" :style="profile.cover ? { backgroundImage: 'url(' + profile.cover + ')' } : {}">
      <div class="hero-top">
        <span class="hero-top-spacer"></span>
        <button v-if="isMe" class="cover-edit" @click="bgOpen = true; loadCovers()"><AppIcon name="image" /> {{ $t('背景') }}</button>
        <button v-if="isMe" class="hero-menu" type="button" :aria-label="$t('打开菜单')" @click="openProfileDrawer"><AppIcon name="menu" /></button>
      </div>
      <div class="hero-main">
        <div class="avatar-wrap">
          <div class="avatar-big" :class="{ clickable: profile.avatar }" :tabindex="profile.avatar ? 0 : -1" :role="profile.avatar ? 'button' : undefined" :aria-label="profile.avatar ? $t('查看头像大图') : undefined" @click="profile.avatar && (viewAvatar = true)" @keydown.enter.prevent.self="profile.avatar && (viewAvatar = true)" @keydown.space.prevent.self="profile.avatar && (viewAvatar = true)" :data-tip="$t('点击查看大图')">
            <img v-if="profile.avatar" :src="profile.avatar" alt="avatar" />
            <span v-else>{{ (profile.nickname || profile.username || '?').slice(0, 1) }}</span>
          </div>
          <label v-if="isMe" class="avatar-edit" :data-tip="$t('更换头像')">
            {{ $t('换') }}
            <input type="file" accept="image/*" hidden @change="onAvatarChange" />
          </label>
        </div>
        <h2 class="nickname">
          {{ profile.nickname || profile.username }}
          <span v-if="profile.level" class="lv-badge" :data-tip="$st(profile.level, 'title') + ' · ' + profile.level.score + $t(' 经验')">LV.{{ profile.level.level }}</span>
          <span v-if="profile.role === 'admin' || profile.role === 'moderator'" class="role-admin-badge">{{ $t('管理员') }}</span>
          <span v-if="profile.badge === 'scholar'" class="badge-scholar" :data-tip="$t('学霸徽章')"><AppIcon name="award" /> {{ $t('学霸') }}</span>
        </h2>
        <p v-if="profile.level && isMe" class="level-line">{{ $st(profile.level, 'title') }} · {{ profile.level.score }} {{ $t('经验') }}<span v-if="profile.level.next_at">{{ $t('，再攒') }} {{ profile.level.next_at - profile.level.score }} {{ $t('到下一级') }}</span></p>
        <div v-if="isMe" class="my-id" :data-tip="$t('点击复制我的 ID')" tabindex="0" role="button" :aria-label="$t('复制我的 ID')" @keydown.enter.prevent.self="copyId" @keydown.space.prevent.self="copyId" @click="copyId">ID: {{ profile.username }} <AppIcon name="copy" /></div>
        <!-- 签名胶囊（与 App 口径对齐）：左对齐、毛玻璃、前置图标；
             自己主页显示 App 里设的 home_signature，他人主页后端不下发签名、退回简介 -->
        <p v-if="profile.home_signature || profile.bio" class="sig-row">
          <span class="sig-capsule"><AppIcon name="pen" /><span>{{ profile.home_signature || profile.bio }}</span></span>
        </p>
        <p v-if="profile.home_signature && profile.bio && profile.bio !== profile.home_signature" class="bio">{{ profile.bio }}</p>
        <p v-if="profile.interests" class="interests"><AppIcon name="target" /> {{ profile.interests }}</p>
        <!-- 统计：笔记 / 关注 / 粉丝 / 获赞；关注与粉丝点开独立列表页 -->
        <div v-if="!profileRestricted" class="hero-stats">
          <button type="button" class="hstat" @click="scrollToTabs"><b>{{ isMe ? notesCount : profile.public_notes }}</b><span>{{ $t('笔记') }}</span></button>
          <button type="button" class="hstat" @click="goFollows('following')"><b>{{ profile.following_count ?? 0 }}</b><span>{{ $t('关注') }}</span></button>
          <button type="button" class="hstat" @click="goFollows('followers')"><b>{{ profile.followers_count ?? 0 }}</b><span>{{ $t('粉丝') }}</span></button>
          <span class="hstat"><b>{{ profile.received_likes ?? 0 }}</b><span>{{ $t('获赞') }}</span></span>
        </div>
        <p v-if="profileRestricted" class="restricted-note">{{ profile.cancelled ? $t('这个账号已注销，主页不再开放') : profile.restricted ? $t('这个账号暂时不可用') : $t('TA 的主页未公开') }}</p>
        <p v-if="isMe" class="hero-sub">
          <span v-if="folderCount !== null">{{ folderCount }} {{ $t('个文件夹') }}</span>
          <span v-if="streak !== null">{{ streak }} {{ $t('天连续复习') }}</span>
          <span v-if="profile.created_at">{{ $t('{when}加入', { when: joinYear(profile.created_at) }) }}</span>
        </p>
        <div v-if="!isMe && !profileRestricted" class="hero-actions">
          <button class="follow-btn" :class="{ on: profile.is_following }" :disabled="followBusy" @click="toggleFollow">{{ profile.is_following ? $t('✓ 已关注') : $t('+ 关注') }}</button>
          <button v-if="profile.friend_state === 'accepted'" class="msg-btn" disabled>{{ $t('已是好友') }}</button>
          <button v-else-if="profile.friend_state === 'outgoing'" class="msg-btn" disabled>{{ $t('申请中') }}</button>
          <button v-else-if="profile.friend_state === 'incoming'" class="msg-btn" @click="router.push('/zhiyu/friends?tab=friends')">{{ $t('待你处理') }}</button>
          <button v-else class="msg-btn" :disabled="friendBusy" @click="requestFriend">{{ friendBusy ? $t('发送中…') : $t('+ 加好友') }}</button>
          <button class="msg-btn" @click="openChat"><AppIcon name="mail" /> {{ $t('消息') }}</button>
        </div>
      </div>
    </div>

      <div class="profile-wrap" :class="{ 'is-me': isMe }">
      <div class="profile-main-col">
      <!-- 成就徽章墙（P2-27）：仅自己主页；已获得亮色、未获得灰色；点开看档位与进度 -->
      <div v-if="isMe && achError && !achievements.length" class="ach-card">
        <div class="ach-head"><span class="ach-title"><AppIcon name="award" /> {{ $t('成就') }}</span></div>
        <p class="ach-empty">{{ $t('成就没加载出来，你的徽章都在。') }}
          <button type="button" class="ach-expand" @click="loadAchievements">{{ $t('重新加载 ›') }}</button></p>
      </div>
      <div v-if="isMe && achievements.length" class="ach-card">
        <div class="ach-head">
          <span class="ach-title"><AppIcon name="award" /> {{ $t('成就') }}</span>
          <span class="ach-count">{{ $t('已获得') }} {{ earnedTiers }} / {{ totalTiers }}</span>
        </div>
        <p v-if="earnedTiers === 0 && !achExpanded" class="ach-empty">
          {{ $t('还没有获得成就，写笔记、坚持阅读就能点亮第一枚。') }}
          <button type="button" class="ach-expand" @click="achExpanded = true">{{ $t('看看有哪些 ›') }}</button>
        </p>
        <div v-if="earnedTiers > 0 || achExpanded" class="ach-grid">
          <button v-for="a in achievements" :key="a.key" type="button" class="ach-item"
                  :class="{ locked: a.tier === 0, 'tier-1': a.tier === 1, 'tier-2': a.tier === 2, 'tier-3': a.tier === 3 }"
                  @click="expandedBadge = expandedBadge === a.key ? null : a.key">
            <span class="ach-ic"><AppIcon :name="a.icon" /></span>
            <span class="ach-name">{{ $t(a.name) }}</span>
            <span class="ach-tier">{{ a.tier ? ['', $t('铜'), $t('银'), $t('金')][a.tier] : $t('未获得') }}</span>
            <span class="ach-prog">{{ a.next ? a.metric + ' / ' + a.next.threshold + ' ' + $t(a.unit) : $t('已满级') }}</span>
          </button>
        </div>
        <div v-if="expandedBadge" class="ach-detail">
          <template v-for="a in achievements" :key="'d-' + a.key">
            <div v-if="a.key === expandedBadge" class="ach-detail-body">
              <div class="ach-detail-title">{{ $t(a.name) }} · {{ $t(a.description) }}</div>
              <div v-for="t in a.tiers" :key="t.tier" class="ach-tier-row">
                <span class="ach-tier-dot" :class="{ got: t.earned }">{{ $t(t.label) }}</span>
                <span>{{ t.threshold }} {{ $t(a.unit) }}</span>
                <span class="ach-tier-state">{{ t.earned ? ($t('已达成 · ') + (t.achieved_at || '').slice(0, 10)) : $t('未达成') }}</span>
              </div>
              <div v-if="a.next" class="ach-detail-next">{{ $t('下一档：') }}{{ $t(a.next.label) }}{{ $t('，还差') }} {{ a.next.remaining }} {{ $t(a.unit) }}</div>
              <div v-else class="ach-detail-next">{{ $t('已达成全部档位') }}</div>
            </div>
          </template>
        </div>
      </div>


      <div v-if="profileRestricted" class="center empty restricted-state">
        <p>{{ profile.cancelled ? $t('这个账号已注销') : profile.restricted ? $t('这个账号暂时不可用') : $t('TA 的主页未公开') }}</p>
        <p>{{ profile.cancelled ? $t('公开笔记会保留，作者显示为已注销用户；这里不再开放关注、好友和消息。') : profile.restricted ? $t('这里暂时不开放关注、好友和消息，公开笔记也先不展示。') : $t('TA 设置了主页不公开，笔记、收藏和阅读足迹都不会在这里显示。') }}</p>
        <button type="button" class="series-btn primary" @click="$router.push('/zhiyu/notes')">{{ $t('去广场看看') }}</button>
      </div>
      <!-- 热力图只在学习统计页（/zhiyu/user/stats）展示，这里不重复；连续天数只留计数行里的数字 -->
      <!-- 阅读足迹：学习统计页的热力图搬到这里重做——按周排的月历格子、铜色深浅、月份标签、图例；
           口径与 MeStats 完全一致（/api/user/heatmap 90 天逐日秒数），他人主页传 ?uid= 看 TA 的 -->
      <section v-if="auth.isLogin && !profileRestricted" class="heat-card" ref="heatCard">
        <div class="heat-head">
          <span class="heat-title"><AppIcon name="chart" /> {{ $t('阅读足迹') }}</span>
          <span class="heat-side">
            <span v-if="isMe && streak !== null" class="heat-streak"><AppIcon name="flame" /> {{ $t('连续复习') }} {{ streak }} {{ $t('天') }}</span>
            <button v-if="isMe" class="heat-more" type="button" @click="$router.push('/zhiyu/user/stats')">{{ $t('完整统计 ›') }}</button>
          </span>
        </div>
        <p v-if="heatActiveDays > 0" class="heat-meta">{{ $t('近 90 天 · 有阅读') }} {{ heatActiveDays }} {{ $t('天 · 共') }} {{ heatTotalMinutes }} {{ $t('分钟') }}</p>
        <div v-if="heatError && heatActiveDays === 0" class="heat-empty">
          {{ isMe ? $t('阅读足迹没加载出来，你的记录还在') : $t('阅读足迹没加载出来') }}
          <button type="button" class="heat-go" @click="loadHeat">{{ $t('重新加载 ›') }}</button>
        </div>
        <div v-else-if="heatActiveDays === 0" class="heat-empty">
          {{ isMe ? $t('还没有阅读记录，读一篇笔记就开始留下足迹') : $t('TA 还没有阅读记录') }}
          <button v-if="isMe" type="button" class="heat-go" @click="$router.push('/zhiyu/notes')">{{ $t('去广场看看 ›') }}</button>
        </div>
        <div v-if="heatActiveDays > 0" class="heat-grid-wrap" tabindex="0" role="img" :aria-label="$t('近 90 天阅读热力图：有阅读 ') + heatActiveDays + $t(' 天，共 ') + heatTotalMinutes + $t(' 分钟')" @mouseleave="heatTip = null">
          <div class="heat-labels">
            <span v-for="(w, i) in heatWeeks.weeks" :key="i" class="heat-label">{{ heatWeeks.labels[i] }}</span>
          </div>
          <div class="heat-grid">
            <div v-for="(w, i) in heatWeeks.weeks" :key="i" class="heat-col">
              <span v-for="(d, j) in w" :key="j" class="heat-dot" aria-hidden="true" :class="d ? 'lv' + d.level : 'blank'" @mouseenter="(e) => d && showHeatTip(e, d)" @click="(e) => d && showHeatTip(e, d)"></span>
            </div>
          </div>
        </div>
        <div v-if="heatTip" class="heat-tip" :style="{ left: heatTip.x + 'px', top: heatTip.y + 'px' }">{{ heatTip.text }}</div>
        <div v-if="heatActiveDays > 0" class="heat-legend"><span>{{ $t('少') }}</span><i class="heat-dot lv0" /><i class="heat-dot lv1" /><i class="heat-dot lv2" /><i class="heat-dot lv3" /><i class="heat-dot lv4" /><span>{{ $t('多') }}</span></div>
      </section>

      <!-- 标签页 -->
      <div v-if="!profileRestricted" class="tabs-row">
        <div class="tabs-btns" role="tablist" :aria-label="$t('主页栏目')">
          <button class="tab" role="tab" :aria-selected="tab === 'notes'" :class="{ on: tab === 'notes' }" @click="switchTab('notes')">{{ $t('笔记') }}<template v-if="!tabErrors.notes">{{ ' ' }}{{ lists.notes.length }}</template></button>
          <button class="tab" role="tab" :aria-selected="tab === 'series'" :class="{ on: tab === 'series' }" @click="switchTab('series')">{{ $t('合集') }}<template v-if="seriesTotal !== null">{{ ' ' }}{{ seriesTotal }}</template></button>
          <button class="tab" role="tab" :aria-selected="tab === 'favorites'" :class="{ on: tab === 'favorites' }" @click="switchTab('favorites')">{{ $t('收藏') }}<template v-if="!tabErrors.favorites">{{ ' ' }}{{ lists.favorites.length }}</template></button>
          <button class="tab" role="tab" :aria-selected="tab === 'likes'" :class="{ on: tab === 'likes' }" @click="switchTab('likes')">{{ $t('点赞') }}<template v-if="!tabErrors.likes">{{ ' ' }}{{ lists.likes.length }}</template></button>
          <button v-if="isMe" class="tab" role="tab" :aria-selected="tab === 'mine'" :class="{ on: tab === 'mine' }" @click="switchTab('mine')">{{ $t('私密') }}<template v-if="!tabErrors.mine">{{ ' ' }}{{ lists.mine.length }}</template></button>
          <button class="tab" role="tab" :aria-selected="tab === 'feed'" :class="{ on: tab === 'feed' }" @click="switchTab('feed')">{{ $t('动态') }}<template v-if="!tabErrors.feed">{{ ' ' }}{{ lists.feed.length }}</template></button>
        </div>
        <div class="tabs-side">
          <div v-if="tab === 'notes' && isMe" class="view-toggle" role="group" :aria-label="$t('视图切换')">
            <button type="button" :aria-pressed="notesView === 'grid'" :class="{ on: notesView === 'grid' }" @click="setNotesView('grid')">{{ $t('格子') }}</button>
            <button type="button" :aria-pressed="notesView === 'list'" :class="{ on: notesView === 'list' }" @click="setNotesView('list')">{{ $t('列表') }}</button>
          </div>
          <input v-if="tab !== 'feed' && tab !== 'series'" v-model="noteQuery" class="tabs-search" :aria-label="$t('搜索本页笔记')" :placeholder="$t('搜索本页笔记…')" />
          <button v-if="isMe" class="p-btn new-note" @click="$router.push('/zhiyu/edit')"><AppIcon name="pen" /> {{ $t('发布笔记') }}</button>
        </div>
      </div>

      <div v-if="!profileRestricted && tab !== 'feed' && tab !== 'series' && tabErrors[tab] && lists[tab].length === 0" class="center empty">
        <p>{{ $t('这一栏没加载出来') }}</p><p>{{ tabErrors[tab] }}</p>
        <button type="button" class="series-btn primary" @click="loadTab(tab)">{{ $t('重新加载') }}</button>
      </div>
      <div v-else-if="!profileRestricted && tab !== 'feed' && tab !== 'series' && lists[tab].length === 0 && !noteQuery.trim()" class="center empty">{{ $t('这里还空空的') }}</div>
      <div v-else-if="!profileRestricted && tab !== 'feed' && tab !== 'series' && filteredNotes.length === 0" class="center empty">{{ $t('没有匹配「') }}{{ noteQuery }}{{ $t('」的笔记') }}</div>
      <!-- 合集 tab：卡片点开进合集详情；空态给去处、失败明说可重试不装空 -->
      <div v-if="!profileRestricted && tab === 'series'" class="series-pane">
        <div v-if="seriesLoading && !seriesItems.length" class="center empty">{{ $t('加载中…') }}</div>
        <div v-else-if="seriesError && !seriesItems.length" class="series-state">
          <p class="series-state-title">{{ $t('合集没加载出来') }}</p>
          <p class="series-state-desc">{{ seriesError }}</p>
          <button type="button" class="series-btn primary" @click="loadSeries(true)">{{ $t('重新加载') }}</button>
        </div>
        <div v-else-if="!seriesItems.length" class="series-state">
          <p class="series-state-title">{{ isMe ? $t('还没有合集') : $t('TA 还没有公开合集') }}</p>
          <p class="series-state-desc">{{ isMe ? $t('在手机 App 里把公开文章编进合集，这里就能看到') : $t('等 TA 把文章编成合集，这里就会出现') }}</p>
          <button type="button" class="series-btn" @click="$router.push('/zhiyu/series')">{{ $t('去广场看看合集') }}</button>
        </div>
        <template v-else>
          <div class="series-grid">
            <button v-for="s in seriesItems" :key="s.id" type="button" class="series-card" @click="$router.push('/zhiyu/series/' + s.id)">
              <BookCover :doc="{ title: s.title, cover: s.cover, type: $t('合集') }" size="lg" />
              <span class="series-meta">{{ seriesMeta(s) }}</span>
              <span v-if="s.description" class="series-desc">{{ s.description }}</span>
            </button>
          </div>
          <div v-if="seriesMoreError" class="series-more-row">
            <span class="series-more-err">{{ seriesMoreError }}</span>
            <button type="button" class="series-btn" :disabled="seriesLoading" @click="loadSeries(seriesRetryReset)">{{ $t('重试') }}</button>
          </div>
          <div v-else-if="seriesHasMore" class="series-more-row">
            <button type="button" class="series-btn" :disabled="seriesLoading" @click="loadSeries(false)">
              {{ seriesLoading ? $t('正在加载…') : $t('查看更多合集（共 ') + seriesTotal + $t(' 本，已显示 ') + seriesItems.length + $t(' 本）') }}</button>
          </div>
        </template>
      </div>
      <div v-if="!profileRestricted && tab === 'feed'" class="feed-list">
        <div v-if="tabErrors.feed && lists.feed.length === 0" class="center empty">
          <p>{{ $t('动态没加载出来') }}</p><p>{{ tabErrors.feed }}</p>
          <button type="button" class="series-btn primary" @click="loadTab('feed')">{{ $t('重新加载') }}</button>
        </div>
        <div v-else-if="lists.feed.length === 0" class="center empty">{{ $t('TA 还没有动态') }}</div>
        <div v-for="(f, i) in lists.feed" :key="i" class="feed-item" :tabindex="f.doc_id ? 0 : -1" :role="f.doc_id ? 'button' : undefined" :aria-label="f.doc_id ? feedText(f) : undefined" @click="f.doc_id && openNote(f.doc_public_id || f.doc_id)" @keydown.enter.prevent.self="f.doc_id && openNote(f.doc_public_id || f.doc_id)" @keydown.space.prevent.self="f.doc_id && openNote(f.doc_public_id || f.doc_id)">
          <span class="feed-ic"><AppIcon :name="feedIcon(f)" /></span>
          <span class="feed-txt">{{ feedText(f) }}</span>
          <span class="feed-time">{{ String(f.ts || '').slice(0, 16) }}</span>
        </div>
      </div>
      <!-- 自己主页的「笔记」tab：默认封面文件夹格子（不逐条列全部笔记，那是书房的事）；可切列表逐条看 -->
      <div v-if="!profileRestricted && tab === 'notes' && isMe && folderTiles && notesView === 'grid' && !noteQuery.trim()" class="folder-grid">
        <div v-for="t in folderTiles" :key="t.key" class="folder-tile" tabindex="0" role="button" :aria-label="$t('打开文件夹「') + t.name + '」，' + t.count + $t(' 篇')" @keydown.enter.prevent.self="$router.push(t.go)" @keydown.space.prevent.self="$router.push(t.go)" @click="$router.push(t.go)">
          <BookCover :doc="t.doc" size="lg" />
          <p class="folder-name">{{ t.name }}</p>
          <p class="folder-count">{{ t.count }} {{ $t('篇') }}</p>
        </div>
      </div>
      <!-- 其它 tab / 别人主页：信息密度更高的行（封面 + 标题 + 摘要 + 日期 + 计数） -->
      <div v-else-if="!profileRestricted && tab !== 'feed' && tab !== 'series'" class="note-list">
        <div v-for="n in filteredNotes" :key="n.id" class="note-row" tabindex="0" role="button" :aria-label="$t('打开《') + n.title + '》'" @keydown.enter.prevent.self="openNote(n.public_id || n.id)" @keydown.space.prevent.self="openNote(n.public_id || n.id)" @click="openNote(n.public_id || n.id)">
          <BookCover :doc="n" size="sm" />
          <div class="note-row-body">
            <div class="note-row-top">
              <span class="type-badge">{{ n.type }}</span>
              <span class="vis" v-if="tab === 'mine'">{{ n.visibility === 'public' ? $t('公开') : $t('私密') }}</span>
              <span class="note-row-date">{{ fmtDate(n.updated_at || n.created_at) }}</span>
            </div>
            <h3 class="note-row-title">{{ n.title }}</h3>
            <p v-if="firstLine(n)" class="note-row-excerpt">{{ firstLine(n) }}</p>
            <div class="card-stats">
              <span><AppIcon name="like" /> {{ n.likes_count }}</span>
              <span><AppIcon name="star" :filled="true" /> {{ n.favorites_count }}</span>
              <span><AppIcon name="chat" /> {{ n.comments_count }}</span>
              <span v-if="showListPipeline(n, auth.user, isMe && (tab === 'mine' || tab === 'notes'))" class="note-pipeline-acts" @click.stop>
                <button type="button" :disabled="!!pipelineBusy" :aria-label="$t('用《') + n.title + $t('》出题到任务中心')" @click="startListPipeline(n, 'questions')">{{ $t('出题到任务中心') }}</button>
                <button type="button" :disabled="!!pipelineBusy" :aria-label="$t('用《') + n.title + $t('》生成闪卡')" @click="startListPipeline(n, 'flashcards')">{{ $t('生成闪卡') }}</button>
              </span>
            </div>
          </div>
        </div>
      </div>
      </div>

      <!-- 右侧栏：他人主页显示 TA 的最新公开笔记 / 关于 TA；自己主页不放关注列表（头区数字点开独立列表页），右侧栏隐藏 -->
      <aside v-if="!isMe && !profileRestricted" class="profile-aside">
        <template>
          <div class="as-card">
            <div class="as-head"><span class="as-title"><AppIcon name="book" /> {{ $t('TA 的最新公开笔记') }}</span></div>
            <div v-if="tabErrors.notes && !lists.notes.length" class="as-empty">{{ $t('笔记没加载出来') }} <button type="button" class="heat-go" @click="loadTab('notes')">{{ $t('重新加载 ›') }}</button></div>
            <div v-else-if="!lists.notes.length" class="as-empty">{{ $t('TA 还没有公开笔记') }}</div>
            <div v-for="n in lists.notes.slice(0, 6)" :key="n.id" class="as-note" tabindex="0" role="button" :aria-label="$t('打开《') + n.title + '》'" @keydown.enter.prevent.self="openNote(n.public_id || n.id)" @keydown.space.prevent.self="openNote(n.public_id || n.id)" @click="openNote(n.public_id || n.id)">
              <span class="as-note-type">{{ n.type }}</span>
              <span class="as-note-title">{{ n.title }}</span>
              <span class="as-note-meta"><AppIcon name="like" /> {{ n.likes_count || 0 }} · <AppIcon name="chat" /> {{ n.comments_count || 0 }}</span>
            </div>
          </div>
          <div class="as-card">
            <div class="as-head"><span class="as-title"><AppIcon name="user" /> {{ $t('关于 TA') }}</span></div>
            <div class="as-bio">{{ profile.bio || $t('这个人很懒，什么也没写') }}</div>
            <div class="as-meta">
              <span v-if="profile.created_at"><AppIcon name="clock" /> {{ $t('{when}加入', { when: joinYear(profile.created_at) }) }}</span>
              <span><AppIcon name="coin" /> {{ profile.points || 0 }} {{ $t('知屿币') }}</span>
              <span><AppIcon name="clock" /> {{ $t('阅读') }} {{ fmtSeconds(profile.read_seconds) }}</span>
              <span v-if="profile.interests"><AppIcon name="target" /> {{ profile.interests }}</span>
            </div>
          </div>
        </template>
      </aside>
    </div>
    </div>

    <!-- 侧边抽屉（仅自己主页）：左上角汉堡打开；头像+名字+简介在顶，设置放最底部；点遮罩/左滑/Esc/× 关闭 -->
    <!-- 更换背景面板 -->
    <div v-if="bgOpen" class="modal-mask" @click.self="bgOpen = false">
      <div class="modal bg-modal" role="dialog" aria-modal="true" :aria-label="$t('更换背景')" v-trap="() => bgOpen = false">
        <h3>{{ $t('更换背景') }}</h3>
        <div class="bg-section">
          <div class="bg-sec-title">{{ $t('默认方案') }}</div>
          <div class="cover-grid">
            <div
              v-for="p in PRESETS" :key="p.name"
              class="cover-thumb"
              :class="{ on: p.cover === null ? !profile.cover : profile.cover === p.cover }"
              :style="p.cover ? { backgroundImage: 'url(' + p.cover + ')' } : {}"
              tabindex="0" role="button" :aria-label="$t('背景方案：{name}', { name: $t(p.name) })" :aria-pressed="p.cover === null ? !profile.cover : profile.cover === p.cover"
              @click="p.cover ? applyCover(p.cover) : resetCover()" @keydown.enter.prevent.self="p.cover ? applyCover(p.cover) : resetCover()" @keydown.space.prevent.self="p.cover ? applyCover(p.cover) : resetCover()"
            >
              <span v-if="!p.cover" class="cover-thumb-default">▦</span>
              <span class="cover-thumb-name">{{ $t(p.name) }}</span>
            </div>
          </div>
        </div>
        <div v-if="coverList.length" class="bg-section">
          <div class="bg-sec-title">{{ $t('历史背景') }}</div>
          <div class="cover-grid">
            <div
              v-for="(h, i) in coverList" :key="i"
              class="cover-thumb"
              :class="{ on: h.current }"
              :style="{ backgroundImage: 'url(' + h.cover + ')' }"
              tabindex="0" role="button" :aria-label="$t('历史背景 ') + (i + 1)" :aria-pressed="!!h.current"
              @click="applyCover(h.cover)" @keydown.enter.prevent.self="applyCover(h.cover)" @keydown.space.prevent.self="applyCover(h.cover)"
            ></div>
          </div>
        </div>
        <div class="modal-actions">
          <button class="cancel" @click="bgOpen = false">{{ $t('取消') }}</button>
          <label class="save upload-bg">{{ $t('上传新背景') }}<input type="file" accept="image/*" hidden @change="onCoverChange" /></label>
        </div>
      </div>
    </div>

    <!-- 查看大头像 -->
    <div v-if="viewAvatar && profile.avatar" class="avatar-view" role="dialog" aria-modal="true" :aria-label="$t('头像大图，点任意处关闭')" v-trap="() => viewAvatar = false" @click="viewAvatar = false">
      <img :src="profile.avatar" alt="avatar" />
    </div>

    <!-- 头像裁剪 -->
    <AvatarCrop :visible="cropVisible" :file="cropFile" @done="onCropDone" @close="cropVisible = false" />
  </div>
</template>

<style scoped>
.profile-page { min-height: 100vh; padding: 80px var(--sp-6) 40px; box-sizing: border-box; overflow-x: hidden; /* 防横向滚动导致弹窗视觉偏移 */ }
/* 移动端：页面左右边距收窄，与其他页面一致；顶栏已撤，顶部不再让 52px 固定栏 */
@media (max-width: 767px) {
  .profile-page { padding: var(--sp-4) 14px 40px; }
}
.profile-state { padding: 28px 20px; text-align: center; }
.ps-title { font-size: var(--fs-lg); font-weight: var(--fw-bold); color: var(--text1); margin: 0 0 8px; }
.ps-desc { color: var(--text2); font-size: var(--fs-md); margin: 0 0 18px; }
.ps-acts { display: flex; gap: 10px; justify-content: center; }
.ps-btn { border: 1px solid var(--border); background: transparent; color: var(--text1); border-radius: 999px; min-height: 40px; padding: 8px 22px; cursor: pointer; font-family: inherit; font-size: var(--fs-md); }
.ps-btn.primary { background: var(--brand-1); border-color: var(--brand-1); color: #fff; }
.center { text-align: center; color: var(--text2); padding: 28px 0; }
.profile-wrap {
  max-width: 1060px; margin: 0 auto;
  display: grid; grid-template-columns: minmax(0, 1fr) 280px; gap: 14px;
  align-items: start;
}
.profile-main-col { min-width: 0; display: flex; flex-direction: column; gap: var(--sp-3); }
.profile-aside { display: flex; flex-direction: column; gap: var(--sp-3); }
.as-card { background: var(--card-bg); border: 1px solid var(--border); border-radius: var(--r-lg); padding: 12px 14px; }
.as-head { display: flex; align-items: center; justify-content: space-between; margin-bottom: 10px; }
.as-title { font-size: 13.5px; font-weight: var(--fw-bold); color: var(--text1); display: inline-flex; align-items: center; gap: 6px; }
.as-title .app-ic { width: 14px; height: 14px; color: var(--brand-1); }
.as-empty { font-size: 12.5px; color: var(--text2); padding: 10px 0; }
.as-note {
  display: flex; align-items: center; gap: 10px; min-height: 40px; box-sizing: border-box; padding: 6px 0; cursor: pointer;
  border-radius: 10px; transition: background .15s; border-bottom: 1px solid color-mix(in srgb, var(--border) 55%, transparent);
}
.as-note:last-child { border-bottom: none; }
.as-note:hover { background: color-mix(in srgb, var(--brand-1) 7%, transparent); }
.as-note-type {
  flex-shrink: 0; font-size: 10.5px; color: #6366f1; background: #eef2ff;
  border-radius: 999px; padding: 2px var(--sp-2);
}
.as-note-title { flex: 1; min-width: 0; font-size: 12.5px; color: var(--text1); overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.as-note-meta { flex-shrink: 0; font-size: var(--fs-xs); color: var(--text2); }
.as-bio { font-size: 12.5px; color: var(--text2); line-height: 1.7; margin-bottom: var(--sp-2); }
.as-meta { display: flex; flex-direction: column; gap: 5px; font-size: var(--fs-sm); color: var(--text2); }
.as-meta span { display: inline-flex; align-items: center; gap: 5px; }
.as-meta .app-ic { width: 13px; height: 13px; }
.as-note-meta { display: inline-flex; align-items: center; gap: 3px; }
.as-note-meta .app-ic { width: 12px; height: 12px; }
.follow-btn {
  min-height: 40px; padding: var(--sp-2) 22px; border-radius: 999px; cursor: pointer;
  border: 1px solid color-mix(in srgb, var(--brand-1) 55%, transparent);
  background: transparent; color: var(--brand-1);
  font-size: var(--fs-md); font-weight: var(--fw-semi); transition: all .18s;
  backdrop-filter: blur(4px);
}
.follow-btn:hover { background: color-mix(in srgb, var(--brand-1) 12%, transparent); }
.follow-btn.on {
  background: color-mix(in srgb, var(--brand-1) 16%, transparent);
  color: var(--brand-1);
  border-color: color-mix(in srgb, var(--brand-1) 42%, transparent);
}
.follow-btn.sm { padding: var(--sp-1) 14px; font-size: var(--fs-sm); }
.p-btn {
  min-height: 40px; padding: 8px 18px; border-radius: 999px; cursor: pointer;
  border: 1px solid var(--border); background: var(--btn-bg);
  color: var(--text1); font-size: 13.5px; font-weight: var(--fw-semi); transition: all .18s;
  display: inline-flex; align-items: center; gap: 5px;
  white-space: nowrap; flex: 0 0 auto;
}
.p-btn .app-ic { width: 15px; height: 15px; }
.p-btn:hover { color: var(--brand-1); border-color: color-mix(in srgb, var(--brand-1) 50%, transparent); }
/* 移动端：主按钮收紧一档，文字链接排一行 */
@media (max-width: 640px) {
  .p-btn { padding: var(--sp-2) var(--sp-4); font-size: var(--fs-md); }
  .pam-links { gap: 13px; font-size: var(--fs-sm); }
}
.msg-btn {
  min-height: 40px; padding: 8px 20px; border-radius: 999px; cursor: pointer;
  border: 1px solid var(--border); background: var(--btn-bg);
  color: var(--text1); font-size: 13.5px; font-weight: var(--fw-semi); transition: all .18s;
  display: inline-flex; align-items: center; gap: 5px;
}
.msg-btn .app-ic { width: 15px; height: 15px; }
.msg-btn:hover { color: var(--brand-1); border-color: color-mix(in srgb, var(--brand-1) 50%, transparent); }
@media (max-width: 900px) { .profile-wrap { grid-template-columns: minmax(0, 1fr); } }

.avatar-wrap { position: relative; display: inline-block; }
.avatar-big {
  width: 64px; height: 64px; border-radius: 50%;
  border: 3px solid var(--bg);
  background: linear-gradient(135deg, var(--brand-1), var(--brand-2));
  color: #fff; font-size: 24px;
  display: flex; align-items: center; justify-content: center;
  overflow: hidden;
}
.avatar-big img { width: 100%; height: 100%; object-fit: cover; }
.avatar-big.clickable { cursor: zoom-in; }
.avatar-view { position: fixed; inset: 0; z-index: 300; background: rgba(0,0,0,.6); display: flex; align-items: center; justify-content: center; cursor: zoom-out; }
.avatar-view img { width: 220px; height: 220px; border-radius: 50%; object-fit: cover; border: 3px solid #fff; box-shadow: 0 8px 40px rgba(0,0,0,.5); }
.avatar-edit {
  position: absolute; bottom: 2px; right: 2px;
  width: 22px; height: 22px; border-radius: 50%;
  background: var(--btn-bg); border: 1px solid var(--border);
  color: var(--text2); font-size: var(--fs-xs); cursor: pointer;
  display: flex; align-items: center; justify-content: center;
}
.nickname { font-size: 19px; font-weight: var(--fw-xbold); margin: 8px 0 var(--sp-1); color: var(--text1); display: flex; align-items: center; gap: 10px; }
.level-line { margin: 0 0 var(--sp-2); font-size: 12.5px; color: var(--brand-1); font-weight: var(--fw-semi); }
.badge-scholar {
  font-size: 11.5px; font-weight: var(--fw-bold);
  padding: 3px 10px; border-radius: 999px;
  color: var(--brand-1);
  background: color-mix(in srgb, var(--brand-1) 12%, transparent);
  border: 1px solid color-mix(in srgb, var(--brand-1) 45%, transparent);
  mix-blend-mode: normal; /* 防止继承父级 difference 混合导致颜色失真 */
  margin-left: var(--sp-2);
  display: inline-flex; align-items: center; gap: var(--sp-1); white-space: nowrap;
}
.badge-scholar .app-ic { width: 12px; height: 12px; }
.role-admin-badge {
  font-size: 11.5px; font-weight: var(--fw-bold);
  padding: 3px 10px; border-radius: 999px;
  color: var(--brand-1);
  background: color-mix(in srgb, var(--brand-1) 12%, transparent);
  border: 1px solid color-mix(in srgb, var(--brand-1) 45%, transparent);
  mix-blend-mode: normal; /* 防止继承父级 difference 混合导致颜色失真 */
  white-space: nowrap;
}

/* ── 成就徽章墙（P2-27）：线条图标 + 铜棕，数字不换行 ── */
.ach-card { background: var(--card-bg); border: 1px solid var(--border); border-radius: 18px; padding: 12px 14px; margin-bottom: var(--sp-3); }
.ach-head { display: flex; justify-content: space-between; align-items: baseline; margin-bottom: var(--sp-3); }
.ach-title { display: inline-flex; align-items: center; gap: 6px; font-size: 14px; font-weight: var(--fw-bold); color: var(--text1); }
.ach-title .app-ic { width: 16px; height: 16px; color: var(--brand-1); }
.ach-count { font-size: var(--fs-sm); color: var(--text2); white-space: nowrap; }
.ach-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; }
.ach-item { display: flex; flex-direction: column; align-items: center; gap: 3px; padding: 10px var(--sp-1) 8px; border: 1px solid var(--border); border-radius: 14px; background: var(--bg-soft, #fff); cursor: pointer; color: var(--text1); font-family: inherit; }
.ach-ic { width: 36px; height: 36px; border-radius: 50%; display: flex; align-items: center; justify-content: center; background: color-mix(in srgb, var(--brand-1) 12%, transparent); color: var(--brand-1); }
.ach-ic .app-ic { width: 20px; height: 20px; }
.ach-item.locked { opacity: .55; }
.ach-item.locked .ach-ic { background: color-mix(in srgb, var(--border) 55%, transparent); color: var(--text2); }
.ach-item.tier-1 .ach-ic { color: #b0703c; }
.ach-item.tier-2 .ach-ic { color: #8b9096; }
.ach-item.tier-3 .ach-ic { color: #c09a3e; }
.ach-name { font-size: var(--fs-md); font-weight: var(--fw-bold); white-space: nowrap; }
.ach-tier { font-size: var(--fs-xs); color: var(--text2); white-space: nowrap; }
.ach-prog { font-size: var(--fs-xs); color: var(--text2); white-space: nowrap; font-variant-numeric: tabular-nums; }
.ach-detail { margin-top: 10px; border-top: 1px dashed var(--border); padding-top: 10px; }
.ach-detail-title { font-size: var(--fs-md); font-weight: var(--fw-bold); color: var(--text1); margin-bottom: var(--sp-2); }
.ach-tier-row { display: flex; align-items: center; gap: 10px; font-size: 12.5px; color: var(--text1); padding: var(--sp-1) 0; }
.ach-tier-dot { width: 22px; height: 22px; border-radius: 50%; display: inline-flex; align-items: center; justify-content: center; font-size: var(--fs-xs); background: color-mix(in srgb, var(--border) 55%, transparent); color: var(--text2); flex: 0 0 auto; }
.ach-tier-dot.got { background: color-mix(in srgb, var(--brand-1) 16%, transparent); color: var(--brand-1); font-weight: var(--fw-bold); }
.ach-tier-state { margin-left: auto; font-size: 11.5px; color: var(--text2); white-space: nowrap; }
.ach-detail-next { margin-top: 6px; font-size: var(--fs-sm); color: var(--text2); }
@media (max-width: 480px) { .ach-grid { gap: var(--sp-2); } .ach-ic { width: 36px; height: 36px; } }
/* 手机端不做卡片：成就与阅读足迹直接铺在暖纸底上——扁平排布，无底色/边框/圆角；
   桌面 1440px 保持原样；文件夹书格是书的设计，不动 */
@media (max-width: 767px) {
  .ach-card { background: transparent; border: none; border-radius: 0; box-shadow: none; padding: 0; margin-bottom: 0; }
  .ach-item { background: transparent; border: none; border-radius: 0; box-shadow: none; padding: 10px 2px var(--sp-2); }
  .ach-ic, .ach-item.locked .ach-ic { width: auto; height: auto; background: transparent; }
  .ach-ic .app-ic { width: 24px; height: 24px; }
  /* 阅读足迹与头区汉堡的覆写在 .heat-card 基样式之后（文件后半段），见该处 */
}
.bio { color: var(--text2); font-size: 14px; margin: var(--sp-1) 0; }
/* 签名胶囊：左对齐毛玻璃 + 前置图标（App 口径） */
.sig-row { margin: var(--sp-2) 0 var(--sp-1); text-align: left; }
.sig-capsule {
  display: inline-flex; align-items: center; gap: 7px; max-width: 100%; box-sizing: border-box;
  padding: 6px 14px 6px 11px; border-radius: 999px;
  background: color-mix(in srgb, var(--card-bg) 55%, transparent);
  border: 1px solid color-mix(in srgb, var(--border) 80%, transparent);
  backdrop-filter: blur(10px) saturate(1.4);
  -webkit-backdrop-filter: blur(10px) saturate(1.4);
  color: var(--text1); font-size: 13.5px; line-height: 1.45;
}
.sig-capsule .app-ic { width: 13px; height: 13px; flex-shrink: 0; color: var(--brand-1); }
.sig-capsule > span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; min-width: 0; }
.ach-empty { margin: 2px 0 0; font-size: 12.5px; color: var(--text2); }
.ach-expand, .heat-go { border: none; background: none; min-height: 40px; padding: 0 4px; cursor: pointer; color: var(--brand-1); font-size: 12.5px; font-weight: var(--fw-semi); }
.interests { color: var(--text2); font-size: var(--fs-md); margin: var(--sp-1) 0; display: flex; align-items: center; gap: 5px; }
.interests .app-ic { width: 14px; height: 14px; }
.my-id {
  display: inline-flex; align-items: center; gap: 5px; font-size: 12.5px; color: var(--text2);
  background: var(--btn-bg); border: 1px solid var(--border);
  min-height: 36px; padding: 5px var(--sp-3); border-radius: 999px; cursor: pointer; margin: 0 0 var(--sp-2);
}
.my-id .app-ic { width: 12px; height: 12px; }
.my-id:hover { color: var(--brand-1); border-color: color-mix(in srgb, var(--brand-1) 45%, transparent); }

.cover-edit {
  min-height: 40px; padding: 8px 14px; border-radius: 999px;
  background: color-mix(in srgb, var(--bg) 55%, transparent); color: var(--text1); font-size: var(--fs-sm); cursor: pointer;
  display: inline-flex; align-items: center; gap: var(--sp-1);
  border: 1px solid var(--border);
}
.cover-edit:hover { border-color: color-mix(in srgb, var(--brand-1) 50%, transparent); color: var(--brand-1); }
/* 头区汉堡（仅手机端显示）：顶栏撤掉后，菜单入口放进封面右上角；桌面端汉堡在侧栏，这里不显示 */
.hero-menu {
  display: none;
  width: 40px; height: 40px; flex-shrink: 0;
  align-items: center; justify-content: center;
  border: 1px solid var(--border); border-radius: 50%;
  background: color-mix(in srgb, var(--bg) 55%, transparent); color: var(--text1); cursor: pointer;
}
.hero-menu .app-ic { width: 18px; height: 18px; }
.cover-edit .app-ic { width: 13px; height: 13px; }
.cover-edit:hover { background: rgba(0,0,0,.5); }
.bg-modal { max-width: 460px; }
.bg-section { margin-bottom: var(--sp-4); }
.bg-sec-title { font-size: 12.5px; color: var(--text2); margin-bottom: var(--sp-2); }
.cover-grid { display: grid; grid-template-columns: repeat(5, 1fr); gap: var(--sp-2); }
.cover-thumb {
  position: relative; aspect-ratio: 1; border-radius: 10px;
  background-size: cover; background-position: center;
  border: 2px solid var(--border); cursor: pointer; overflow: hidden;
  transition: transform .15s;
}
.cover-thumb:hover { transform: scale(1.06); }
.cover-thumb::after {
  content: '';
  position: absolute; left: 0; right: 0; bottom: 0; height: 46%;
  background: linear-gradient(180deg, rgba(0,0,0,0) 0%, rgba(0,0,0,.38) 100%);
  border-radius: 0 0 8px 8px;
  pointer-events: none;
}
.cover-thumb.on { border-color: var(--brand-1); box-shadow: 0 0 0 2px color-mix(in srgb, var(--brand-1) 40%, transparent); }
.cover-thumb-default {
  position: absolute; inset: 0; display: flex; align-items: center; justify-content: center;
  font-size: var(--fs-xxl); color: var(--text2); background: var(--btn-bg);
}
.cover-thumb-name { position: absolute; left: 6px; bottom: 5px; z-index: 1; font-size: 10.5px; color: #fff; text-shadow: 0 1px 2px rgba(0,0,0,.55); }
.upload-bg { display: inline-flex; align-items: center; }

.center.small { font-size: 12.5px; padding: var(--sp-3) 0; }

/* 合集 tab：与合集页（Series.vue）同形态的书卡格子，颜色全走主题变量 */
.series-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: 18px 14px; padding-top: var(--sp-2); }
.series-card { display: flex; flex-direction: column; gap: 6px; background: none; border: none; cursor: pointer; text-align: left; font-family: inherit; padding: 0; min-width: 0; }
.series-card :deep(.book-cover) { width: 100%; aspect-ratio: 3 / 4; height: auto; }
.series-meta { font-size: var(--fs-xs); color: var(--text2); }
.series-desc { font-size: var(--fs-sm); color: var(--text2); display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
.series-state { text-align: center; padding: 36px 20px; }
.series-state-title { font-size: var(--fs-lg); font-weight: var(--fw-bold); color: var(--text1); margin: 0 0 8px; }
.series-state-desc { color: var(--text2); font-size: var(--fs-md); margin: 0 0 18px; }
.series-btn { border: 1px solid var(--border); background: transparent; color: var(--text1); border-radius: 999px; min-height: 40px; padding: 8px 22px; cursor: pointer; font-family: inherit; font-size: var(--fs-md); }
.series-btn.primary { background: var(--brand-1); border-color: var(--brand-1); color: #fff; }
.series-btn:disabled { opacity: .55; cursor: default; }
.series-more-row { display: flex; gap: 10px; align-items: center; justify-content: center; margin-top: 16px; flex-wrap: wrap; }
.series-more-err { color: var(--danger, #b3402e); font-size: var(--fs-sm); }
@media (max-width: 640px) {
  .series-grid { grid-template-columns: repeat(auto-fill, minmax(104px, 1fr)); gap: 18px 14px; }
  /* 六个 tab 在手机上收紧内边距，尽量一屏看全、少横滑 */
  .tab { padding: var(--sp-2) 12px; }
}

.tabs-row { display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap; }
/* pill 跳动修复：按钮行单行不换行（横向可滑），选中只变底色/文字色，尺寸与未选中完全一致
   （旧 bug：flex-wrap 换行 + 选中 font-weight 600 变宽，换行点跟着变，"动态"会跳一下） */
.tabs-btns { display: flex; gap: var(--sp-2); flex-wrap: nowrap; overflow-x: auto; scrollbar-width: none; flex: 0 1 auto; min-width: 0; }
.tabs-btns::-webkit-scrollbar { display: none; }
.tabs-side { flex: 1; display: flex; align-items: center; gap: var(--sp-2); min-width: 0; }
.tabs-search {
  flex: 1; min-width: 0;
  min-height: 40px; box-sizing: border-box; padding: 8px var(--sp-3); border-radius: 10px; border: 1px solid var(--border);
  background: var(--btn-bg); color: var(--text1); font-size: 12.5px; outline: none;
  transition: border-color .18s;
}
.tabs-search:focus { border-color: color-mix(in srgb, var(--brand-1) 55%, transparent); }
.tabs-search::placeholder { color: var(--text2); }
.view-toggle {
  display: flex;
  flex-shrink: 0;
  border: 1px solid var(--border);
  border-radius: 999px;
  overflow: hidden;
  background: var(--btn-bg);
}
.view-toggle button {
  border: none;
  background: transparent;
  min-height: 40px; padding: 8px var(--sp-3);
  font-size: var(--fs-sm);
  font-weight: var(--fw-bold);
  color: var(--text2);
  cursor: pointer;
  white-space: nowrap;
}
.view-toggle button.on { background: var(--brand-1); color: #fff; }
.new-note { white-space: nowrap; }
.tab {
  flex: 0 0 auto; min-height: 40px; padding: var(--sp-2) 16px; border: none; border-radius: 999px;
  background: transparent; color: var(--text2); font-size: 13.5px; font-weight: var(--fw-semi); cursor: pointer;
  transition: background .2s, color .2s; white-space: nowrap;
}
.tab.on { background: var(--card-bg); color: var(--brand-1); box-shadow: var(--shadow-1); }

.feed-list { display: flex; flex-direction: column; gap: 6px; }
.feed-item {
  display: flex; align-items: center; gap: var(--sp-3);
  padding: 10px 14px; border-radius: var(--r-md);
  background: var(--bg-soft); border: 1px solid var(--border);
  cursor: pointer; transition: all .2s;
}
.feed-item:hover { transform: translateX(4px); border-color: color-mix(in srgb, var(--brand-1) 40%, transparent); }
.feed-ic { font-size: var(--fs-lg); display: inline-flex; color: var(--brand-1); }
.feed-ic .app-ic { width: 15px; height: 15px; }
.feed-txt { flex: 1; font-size: 13.5px; color: var(--text1); overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.feed-time { font-size: var(--fs-sm); color: var(--text2); flex-shrink: 0; }
.note-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(240px, 1fr)); gap: 14px; }
/* 封面文件夹格子：每格一张大封面 + 夹名 + 篇数，点开进书房对应文件夹 */
.folder-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(120px, 1fr));
  gap: var(--sp-4) var(--sp-3);
}
.folder-tile { cursor: pointer; text-align: center; }
.folder-tile .book-cover { margin: 0 auto; box-shadow: 0 4px 14px rgba(0, 0, 0, .16); }
.folder-tile:active .book-cover { transform: scale(.97); }
.folder-name { margin: var(--sp-2) 0 0; font-size: 13.5px; font-weight: var(--fw-bold); color: var(--text1); overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.folder-count { margin: 2px 0 0; font-size: 11.5px; color: var(--text2); }
/* 信息行：封面缩略图 + 标题 + 摘要 + 日期 + 计数（比原来只有标题多得多） */
.note-list { display: flex; flex-direction: column; gap: 8px; }
.note-row {
  display: flex; gap: var(--sp-3); align-items: flex-start;
  background: var(--card-bg); border: 1px solid var(--border);
  border-radius: 14px; padding: 10px 14px; cursor: pointer;
}
.note-row:active { transform: scale(.99); }
.note-row-body { flex: 1; min-width: 0; }
.note-pipeline-acts { margin-left: auto; display: inline-flex; gap: 6px; flex-wrap: wrap; }
.note-pipeline-acts button { border: 1px solid var(--border); background: transparent; color: var(--text1); border-radius: 999px; min-height: 40px; padding: 6px 12px; cursor: pointer; font-size: var(--fs-sm); }
.note-pipeline-acts button:hover { color: var(--brand-1); border-color: var(--brand-1); }
.note-pipeline-acts button:disabled { opacity: .55; cursor: default; }
.note-row-top { display: flex; align-items: center; gap: var(--sp-2); margin-bottom: var(--sp-1); }
.note-row-date { margin-left: auto; font-size: var(--fs-xs); color: var(--text2); flex-shrink: 0; }
.note-row-title { font-family: var(--font-display); font-size: 15.5px; font-weight: var(--fw-bold); margin: 0 0 3px; color: var(--text1); line-height: 1.45; overflow: hidden; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; }
.note-row-excerpt { margin: 0 0 6px; font-size: 12.5px; color: var(--text2); line-height: 1.55; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.note-card {
  background: var(--card-bg); border: 1px solid var(--border);
  border-radius: var(--r-lg); padding: 14px 16px; cursor: pointer;
  transition: transform .25s, border-color .25s;
}
.note-card:hover { transform: translateY(-3px); border-color: color-mix(in srgb, var(--brand-1) 40%, transparent); }
.card-top { display: flex; justify-content: space-between; margin-bottom: var(--sp-2); }
.type-badge {
  font-size: var(--fs-xs); padding: 2px 9px; border-radius: 999px;
  color: var(--brand-1); background: color-mix(in srgb, var(--brand-1) 12%, transparent);
}
.vis { font-size: var(--fs-xs); color: var(--text2); }
.card-title { font-size: var(--fs-base); font-weight: var(--fw-bold); margin: 0 0 6px; color: var(--text1); line-height: 1.4; }
.card-stats { display: flex; gap: var(--sp-3); font-size: var(--fs-sm); color: var(--text2); }
.card-stats span { display: inline-flex; align-items: center; gap: 3px; }
.card-stats .app-ic { width: 13px; height: 13px; }
.empty { color: var(--text2); }

.modal-mask {
  position: fixed; inset: 0; z-index: 200;
  background: var(--overlay-bg);
  display: flex; align-items: center; justify-content: center;
  padding: var(--sp-4);
  box-sizing: border-box;
}
.modal {
  margin: 0 auto;
  width: 400px; max-width: 92vw;
  background: var(--bg-soft); border: 1px solid var(--border);
  border-radius: 18px; padding: 20px;
}
/* 移动端：编辑资料等弹窗收小 */
@media (max-width: 640px) {
  .modal {
    max-width: 86vw;
    padding: 18px var(--sp-4);
    border-radius: 14px;
  }
}
.modal h3 { margin: 0 0 var(--sp-4); color: var(--text1); }
.modal-actions { display: flex; justify-content: flex-end; gap: 10px; margin-top: var(--sp-2); }
.cancel { min-height: 40px; padding: var(--sp-2) 18px; border-radius: 999px; border: 1px solid var(--border); background: transparent; color: var(--text2); cursor: pointer; }
.save { min-height: 40px; padding: var(--sp-2) 20px; border: none; border-radius: 999px; background: linear-gradient(135deg, var(--brand-1), var(--brand-2)); color: #fff; cursor: pointer; font-weight: var(--fw-semi); }

/* ══ 全幅头：背景铺满到内容区边缘（桌面顶到壳顶，手机左右出血、留在手机顶栏之下），不再是浮着的白卡 ══ */
.profile-hero {
  position: relative;
  margin: -80px -24px 0;
  padding: 88px 28px 18px;
  background:
    radial-gradient(120% 90% at 85% 0%, color-mix(in srgb, var(--brand-2) 32%, transparent), transparent 55%),
    linear-gradient(150deg, color-mix(in srgb, var(--brand-1) 26%, transparent), color-mix(in srgb, var(--brand-2) 18%, transparent) 55%, transparent);
  background-size: cover;
  background-position: center;
  border-bottom: 1px solid var(--border);
  overflow: hidden;
}
/* 有封面图时：暖纸底渐变罩住下半部，保证文字可读 */
.profile-hero.has-cover::after {
  content: '';
  position: absolute; inset: 0; z-index: 0; pointer-events: none;
  background: linear-gradient(180deg, color-mix(in srgb, var(--bg) 18%, transparent) 0%, color-mix(in srgb, var(--bg) 62%, transparent) 45%, var(--bg) 100%);
}
/* 玄黑下浅色封面整块发亮与黑底打架：罩暗加重，封面只透出氛围、文字区落回黑底 */
:root[data-theme='black'] .profile-hero.has-cover::after {
  background: linear-gradient(180deg, color-mix(in srgb, var(--bg) 58%, transparent) 0%, color-mix(in srgb, var(--bg) 84%, transparent) 42%, var(--bg) 88%);
}
.profile-hero > * { position: relative; z-index: 1; }
.profile-hero .hero-main { max-width: 1004px; margin: 0 auto; }
.profile-hero .hero-top { max-width: 1004px; margin: 0 auto 6px; display: flex; align-items: center; }
.hero-top-spacer { flex: 1; }
.hero-stats { display: flex; gap: 22px; margin: var(--sp-3) 0 0; flex-wrap: wrap; }
.hstat {
  display: flex; flex-direction: row; align-items: baseline; gap: 5px;
  background: none; border: none; min-height: 40px; padding: 6px 0; cursor: pointer; font-family: inherit; white-space: nowrap;
}
button.hstat:hover b { color: var(--brand-1); }
.hstat b { font-size: 16px; color: var(--text1); font-variant-numeric: tabular-nums; }
.hstat span { font-size: var(--fs-sm); color: var(--text2); }
span.hstat { cursor: default; }
.hero-sub { display: flex; flex-wrap: wrap; gap: 6px 18px; margin: 8px 0 0; font-size: 12.5px; color: var(--text2); }
.hero-sub span + span::before { content: '·'; margin-right: 18px; color: var(--text2); }
.hero-actions { display: flex; gap: 10px; margin-top: var(--sp-3); flex-wrap: wrap; }
.hero-actions .follow-btn, .hero-actions .msg-btn { white-space: nowrap; }
@media (max-width: 480px) {
  .hero-actions { gap: 8px; }
  .hero-actions .follow-btn { padding: var(--sp-2) 16px; }
  .hero-actions .msg-btn { padding: 8px 14px; }
}
/* 自己主页单列（右侧栏已拿掉关注/粉丝卡片，不再占 280px） */
.profile-wrap.is-me { grid-template-columns: minmax(0, 1fr); }
@media (max-width: 767px) {
  .profile-hero { margin: -16px -14px 0; padding: var(--sp-4) var(--sp-4) 20px; /* 顶栏已撤：封面顶到页面顶边，不再留死空白 */ }
  .profile-hero .hero-main, .profile-hero .hero-top { max-width: none; }
  .hero-stats { gap: 20px; }
  .hero-menu { display: inline-flex; }
}

/* ══ 阅读足迹（热力图重做）：按周排的月历格子 + 铜色深浅 + 月份标签 + 图例 ══ */
.restricted-note { color: var(--text2); font-size: 13.5px; margin: 10px 0 0; }
.restricted-state p { margin: 0 0 8px; }
.heat-card { position: relative; background: var(--card-bg); border: 1px solid var(--border); border-radius: 18px; padding: 14px 16px; }
/* 手机端不做卡片（续）：阅读足迹同成就一样铺平。
   注意：这两条基样式在文件后半段，覆写必须放在它们之后（与成就那段分开放），否则会被基样式盖掉 */
@media (max-width: 767px) {
  .heat-card { background: transparent; border: none; border-radius: 0; box-shadow: none; padding: 0; }
}
.heat-head { display: flex; justify-content: space-between; align-items: center; gap: 10px; flex-wrap: wrap; }
.heat-title { display: inline-flex; align-items: center; gap: 6px; font-size: 14px; font-weight: var(--fw-bold); color: var(--text1); }
.heat-title .app-ic { width: 16px; height: 16px; color: var(--brand-1); }
.heat-side { display: inline-flex; align-items: center; gap: var(--sp-3); }
.heat-streak { display: inline-flex; align-items: center; gap: var(--sp-1); font-size: var(--fs-sm); font-weight: var(--fw-bold); color: var(--brand-1); }
.heat-streak .app-ic { width: 14px; height: 14px; }
.heat-more { border: none; background: none; color: var(--text2); font-size: var(--fs-sm); cursor: pointer; min-height: 40px; padding: 0 4px; }
.heat-more:hover { color: var(--brand-1); }
.heat-meta { margin: 6px 0 10px; font-size: var(--fs-sm); color: var(--text2); }
.heat-empty { font-size: 12.5px; color: var(--text2); padding: 6px 0 10px; }
.heat-grid-wrap { overflow-x: auto; scrollbar-width: none; padding-bottom: 2px; }
.heat-grid-wrap::-webkit-scrollbar { display: none; }
.heat-labels, .heat-grid { display: flex; gap: 3px; }
.heat-labels { margin-bottom: var(--sp-1); }
.heat-label { flex: 0 0 auto; width: 14px; font-size: 10px; color: var(--text2); white-space: nowrap; overflow: visible; }
.heat-col { flex: 0 0 auto; width: 14px; display: flex; flex-direction: column; gap: 3px; }
.heat-dot { width: 14px; height: 14px; border-radius: var(--r-xs); background: color-mix(in srgb, var(--border) 60%, transparent); }
/* 悬停提示：深棕气泡，划过格子立刻出现（代替系统 title） */
.heat-tip {
  position: absolute;
  transform: translate(-50%, -100%);
  background: rgba(43, 33, 24, .94);
  color: #f5efe2;
  font-size: var(--fs-sm);
  line-height: 1;
  white-space: nowrap;
  padding: 7px 10px;
  border-radius: var(--r-sm);
  pointer-events: none;
  box-shadow: 0 6px 18px rgba(0, 0, 0, .25);
  z-index: 5;
}
.heat-dot.blank { background: transparent; }
.heat-dot.lv1 { background: color-mix(in srgb, var(--brand-1) 28%, transparent); }
.heat-dot.lv2 { background: color-mix(in srgb, var(--brand-1) 50%, transparent); }
.heat-dot.lv3 { background: color-mix(in srgb, var(--brand-1) 72%, transparent); }
.heat-dot.lv4 { background: var(--brand-1); }
.heat-legend { display: flex; align-items: center; justify-content: flex-end; gap: var(--sp-1); margin-top: 8px; font-size: var(--fs-xs); color: var(--text2); }
.heat-legend .heat-dot { width: 12px; height: 12px; }
/* ── 宽屏放宽（批次12-5，仿广场 batch 8 断点）：2048 宽屏上 1060px 上限两边空 400–500px；
     ≥1440px 放宽一档、≥1760px 再放宽一档；右栏同步加宽，全幅头内宽跟着对齐；
     笔记列表宽屏改双列（自己主页单列也一样，双列填满加宽后的主栏）；
     窄屏/手机端不走这几条，保持现状。
     注意：这段必须放在样式最后——.note-list/.ach-grid/.hero-main 的基样式在文件前半段，
     同权重的媒体查询放前面会被基样式盖掉 ── */
@media (min-width: 1440px) {
  .profile-wrap { max-width: 1400px; grid-template-columns: minmax(0, 1fr) 300px; }
  .profile-hero .hero-main, .profile-hero .hero-top { max-width: 1344px; }
  .note-list { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--sp-3); }
  .ach-grid { grid-template-columns: repeat(4, 1fr); }
}
@media (min-width: 1760px) {
  .profile-wrap { max-width: 1640px; grid-template-columns: minmax(0, 1fr) 320px; }
  .profile-hero .hero-main, .profile-hero .hero-top { max-width: 1584px; }
  .ach-grid { grid-template-columns: repeat(6, 1fr); }
}

/* mobile390-touch：数据/标签页/搜索/AI 小钮手机上够高 */
@media (max-width: 768px) {
  .hstat { min-height: 40px; padding: 6px 4px; }
  .tab { min-height: 44px; }
  .tabs-search { min-height: 44px; }
  .note-pipeline-acts button { min-height: 40px; padding: 6px 12px; }
}

</style>