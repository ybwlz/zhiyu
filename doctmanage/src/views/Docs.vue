<!-- 阅览室（微信读书「在读」式）：只讲三件事——正在读 / 桌上的书 / 读完。
     不再是三栏阅读器：点开任何一本书都去 /zhiyu/notes/:key 全屏阅读；
     /zhiyu/docs/:key 的旧链接也在这里直接转到全屏阅读器（路由本身保留）。
     文件夹管理在书房（Admin.vue），不在这里。
     进度说明：后端没有逐篇进度字段（GET /api/reading-list 只返回 DOC_SELECT
     字段 + in_room；read_logs 只有累计秒数且无按篇查询接口），所以进度条与
     「已读至 …」来自阅读器写在本地的 zhiyu_progress_<docId>（滚动位置 + 当前小节）；
     没读过的书显示「上次读到这里 · 最近更新时间」。 -->
<script setup>
import { onMounted, onUnmounted, computed, ref, watch } from 'vue'
import toast from '@/utils/toast.js'
import { useRoute, useRouter } from 'vue-router'
import api from '@/utils/api.js'
import { netErrorText, onNetRecovered } from '@/utils/netState.js'
import { useAuthStore } from '@/stores/auth.js'
import { t } from '@/i18n/index.js'
import { humanError } from '@/utils/humanError.js'

import AppIcon from '@/design/AppIcon.vue'
import BookCover from '@/components/BookCover.vue'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

// /zhiyu/docs/:key 不再就地渲染正文：直接转全屏阅读器（旧链接继续可用）
const redirectToReader = (key) => {
  if (key) router.replace('/zhiyu/notes/' + key + '?from=docs')
}
if (route.params.key) redirectToReader(route.params.key)
watch(() => route.params.key, (key) => { if (key) redirectToReader(key) })

// ── 阅览室数据：GET /api/reading-list（按加入时间倒序，第一项 = 最近在读） ──
const roomList = ref([])
const roomLoading = ref(false)
const roomError = ref('')
const roomLoaded = ref(false)
let roomSeq = 0
const loadRoom = async () => {
  if (!auth.isLogin) { roomList.value = []; return }
  const seq = ++roomSeq
  // 已有旧书时静默刷新，不闪「正在摆书」塌掉整页
  if (!roomLoaded.value) roomLoading.value = true
  try {
    const res = await api.get('/reading-list')
    if (seq !== roomSeq) return // 旧请求后回来不盖新结果
    roomList.value = Array.isArray(res.data) ? res.data : []
    roomError.value = ''
    roomLoaded.value = true
  } catch (e) {
    if (seq !== roomSeq) return
    // 失败不装空：没旧数据明说重试，有旧数据留旧并提示可能不是最新
    roomError.value = netErrorText(e, t('阅览室没加载出来'))
  }
  if (seq === roomSeq) roomLoading.value = false
}

// ── 文件夹名：GET /api/folders 拍平为 id→显示名（嵌套用「父 / 子」全路径） ──
//    注意放 watcher 前面：watch immediate 会立刻执行，const 有 TDZ
const folderNameMap = ref({})
const flatFolderOrder = ref([])
const foldersError = ref('')
let foldersSeq = 0
const loadFolders = async () => {
  if (!auth.isLogin) { folderNameMap.value = {}; flatFolderOrder.value = []; return }
  const seq = ++foldersSeq
  try {
    const res = await api.get('/folders')
    if (seq !== foldersSeq) return
    const tree = Array.isArray(res.data) ? res.data : []
    const map = {}
    const order = []
    const walk = (nodes, prefix) => {
      nodes.forEach(n => {
        const label = prefix ? `${prefix} / ${n.name}` : n.name
        map[n.id] = label
        order.push(n.id)
        if (n.children?.length) walk(n.children, label)
      })
    }
    walk(tree, '')
    folderNameMap.value = map
    flatFolderOrder.value = order
    foldersError.value = ''
  } catch (e) {
    // 拉不到明说可重试，不装「全是未分类」假分组（留旧分组）
    if (seq === foldersSeq && !flatFolderOrder.value.length) foldersError.value = t('文件夹没加载出来，书先按未分类摆，可以重试')
  }
}

// watcher 必须放在 loadRoom/loadFolders 两个 const 定义之后：
// immediate 回调在 watch() 调用时立刻执行，const 有 TDZ
const myNotes = ref([])
const selectedAdd = ref([])
watch(() => auth.isLogin, (v) => {
  if (v) { loadRoom(); loadFolders() }
  else {
    // 登出立刻清桌：换账号登录时不闪上一个人的书，旧请求回来也不盖
    roomSeq++; foldersSeq++
    roomList.value = []
    roomLoaded.value = false
    roomError.value = ''
    folderNameMap.value = {}; flatFolderOrder.value = []
    myNotes.value = []; selectedAdd.value = []
  }
}, { immediate: true })
// 原 onMounted 里又 loadRoom+loadFolders 一遍：已登录时首屏 4 请求打同一份数据，删（2026-12-27）

// ── 阅读进度：云端优先（reading-list 接口带 progress_pct/heading/finished），本地兜底 ──
//    云端是阅读器滚动时同步的（NoteReader.saveProgress），换设备也带走；本地 zhiyu_progress_<docId> 只作离线兜底。
const FINISHED_PCT = 98
const progressOf = (doc) => {
  if (doc && typeof doc.progress_pct === 'number') {
    return { pct: doc.progress_pct, heading: doc.progress_heading || null, ts: doc.progress_updated_at ? new Date(doc.progress_updated_at).getTime() : null }
  }
  try {
    const raw = localStorage.getItem('zhiyu_progress_' + doc.id)
    if (!raw) return null
    const p = JSON.parse(raw)
    if (typeof p.pct !== 'number') return null
    return p
  } catch (e) { return null }
}
const finishedList = computed(() => roomList.value.filter(d => (progressOf(d)?.pct ?? 0) >= FINISHED_PCT))
const readingList = computed(() => roomList.value.filter(d => (progressOf(d)?.pct ?? 0) < FINISHED_PCT))
const currentRead = computed(() => readingList.value[0] || null)

// ── 搜索 / 类型过滤（简报搜索框跳过来带 ?search=，保持可用） ──
const searchText = ref(route.query.search || '')
const filterType = ref(route.query.type || '')
watch(() => route.query.search, (s) => { searchText.value = s || '' })
watch(() => route.query.type, (t) => { filterType.value = t || '' })
const matchFilter = (d) => {
  // 搜索：标题 + 分类 + 作者 + 正文摘要，不区分大小写（之前只搜标题且区分大小写）
  if (searchText.value) {
    const q = searchText.value.toLowerCase()
    const hay = [d.title, d.type, d.author_nickname, d.author_username, d.excerpt]
      .filter(Boolean).join(' ').toLowerCase()
    if (!hay.includes(q)) return false
  }
  if (filterType.value && (d.type || '未分类') !== filterType.value) return false
  return true
}
const waitingList = computed(() => readingList.value.slice(1).filter(matchFilter))
const finishedFiltered = computed(() => finishedList.value.filter(matchFilter))
const currentVisible = computed(() => {
  const c = currentRead.value
  return c && matchFilter(c) ? c : null
})

// ── 类型 chips：按桌上书的真实 type 分组，有数据的类型才出现 ──
const typeOptions = computed(() => {
  const map = new Map()
  roomList.value.forEach(d => {
    const t = d.type || '未分类'
    map.set(t, (map.get(t) || 0) + 1)
  })
  return [...map.entries()].map(([name, count]) => ({ name, count }))
})
const setType = (t) => { filterType.value = t }
// 筛选的类型最后一本被移出后 chips 消失，筛选不能进死胡同：自动清掉
watch(typeOptions, (opts) => {
  if (filterType.value && !opts.some(o => o.name === filterType.value)) filterType.value = ''
})

// ── 空“读完”折叠：默认收起成一行，点开才看说明 ──
const finishedOpen = ref(false)

// ── 文件夹分组：桌上的书与读完都按 folder_id 分组；没有文件夹的书进「未分类」组 ──
const UNCATEGORIZED_KEY = 'uncat'
const groupDocs = (docs) => {
  const byKey = new Map()
  docs.forEach(d => {
    const key = d.folder_id ?? UNCATEGORIZED_KEY
    if (!byKey.has(key)) byKey.set(key, [])
    byKey.get(key).push(d)
  })
  const groups = []
  // 文件夹按树内顺序；folder_id 指向已删文件夹的孤儿并入未分类
  const orphans = []
  byKey.forEach((list, key) => {
    if (key === UNCATEGORIZED_KEY) return
    if (flatFolderOrder.value.includes(key)) {
      groups.push({ key, name: folderNameMap.value[key], docs: list })
    } else {
      orphans.push(...list)
    }
  })
  groups.sort((a, b) => flatFolderOrder.value.indexOf(a.key) - flatFolderOrder.value.indexOf(b.key))
  const uncat = [...(byKey.get(UNCATEGORIZED_KEY) || []), ...orphans]
  if (uncat.length) groups.push({ key: UNCATEGORIZED_KEY, name: '未分类', docs: uncat })
  return groups
}
const waitingGroups = computed(() => groupDocs(waitingList.value))
const finishedGroups = computed(() => groupDocs(finishedFiltered.value))
// 展开状态：默认全部展开——等读/读完的书与进度直接摆出来（与 App 两排书
// 直接可见同口径），不用先点开文件夹头才看得到书；想收起的组记进
// closedFolders。搜索/类型筛选时有结果的组一律展开。
// 注意：等读区与读完区各有一套同名文件夹，展开状态必须按区段分开存
// （否则读完区展开「未分类」，等读区的「未分类」会被迫一起展开）。
const closedFolders = ref(new Set())
const isGroupOpen = (sec, key) => {
  if (searchText.value || filterType.value) return true
  return !closedFolders.value.has(sec + ':' + key)
}
const toggleGroup = (sec, key) => {
  const s = new Set(closedFolders.value)
  const k = sec + ':' + key
  if (s.has(k)) s.delete(k)
  else s.add(k)
  closedFolders.value = s
}
// 搜索/筛选全无匹配才说没有：当前书不匹配但等读/读完有匹配时，
// 不能一边列着结果一边喊没有匹配
const noMatchAtAll = computed(() =>
  !!(searchText.value || filterType.value) && !currentVisible.value &&
  !waitingList.value.length && !finishedFiltered.value.length)

// ── 时间文案 ──
const fmtDateTime = (s) => {
  if (!s) return ''
  const d = new Date(s)
  if (Number.isNaN(d.getTime())) return ''
  const now = new Date()
  const sameDay = (a, b) => a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate()
  const yest = new Date(now)
  yest.setDate(now.getDate() - 1)
  const hm = `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
  if (sameDay(d, now)) return t('今天 {time}', { time: hm })
  if (sameDay(d, yest)) return t('昨天 {time}', { time: hm })
  return t('{m}月{d}日', { m: d.getMonth() + 1, d: d.getDate() })
}
const fmtRelative = (ts) => {
  if (!ts) return ''
  const diff = Date.now() - ts
  if (diff < 0) return t('刚刚')
  const m = Math.floor(diff / 60000)
  if (m < 1) return t('刚刚')
  if (m < 60) return t('{n}分钟前', { n: m })
  const h = Math.floor(m / 60)
  if (h < 24) return t('{n}小时前', { n: h })
  const d = Math.floor(h / 24)
  if (d < 30) return t('{n}天前', { n: d })
  return fmtDateTime(ts)
}
// 「已读至 第三章 PID控制基础 · 32分钟前」——heading 与时间都来自真实记录
const progressText = (doc) => {
  const p = progressOf(doc)
  if (p && p.pct > 0) {
    const where = p.heading ? t('已读至 {heading}', { heading: p.heading }) : t('已读到这里')
    const when = fmtRelative(p.ts)
    return when ? `${where} · ${when}` : where
  }
  const when = fmtDateTime(doc.updated_at || doc.created_at)
  return when ? t('上次读到这里') + ' · ' + when : t('上次读到这里')
}
const progressPct = (doc) => Math.round(progressOf(doc)?.pct ?? 0)

// ── 打开 / 移出 / 加入 ──
const openDoc = (doc) => {
  const key = doc.public_id || doc.id
  // 从阅览室进阅读器 = 沉浸模式（只剩文章 + 上下篇，见 NoteReader 的 immersive）
  if (key) router.push('/zhiyu/notes/' + key + '?from=docs')
}
const removing = ref({})
const removeFromRoom = async (doc) => {
  if (removing.value[doc.id] || batchAdding.value) return
  removing.value[doc.id] = true
  try {
    await api.delete('/reading-list/' + doc.id)
    roomList.value = roomList.value.filter(d => d.id !== doc.id)
    toast.success(t('已移出阅览室'))
  } catch (e) {
    // 失败不假成功：书还留在桌上，明说可重试
    toast.error(netErrorText(e, t('没移出成功，书还在桌上，可以重试')))
  }
  removing.value[doc.id] = false
}
// 手动标记读完 / 移出读完（P0-9 补齐）：走已有云端进度接口 POST /reading-progress，
// 100% = 读完、0% = 移出读完；98% 阈值只作自动判定的默认。写完同步本地字段，立刻重算分区。
const marking = ref({})
const toggleFinished = async (doc, mark) => {
  if (marking.value[doc.id]) return
  marking.value[doc.id] = true
  const pct = mark ? 100 : 0
  try {
    await api.post('/reading-progress', {
      doc_id: doc.id,
      pct,
      heading: mark ? (progressOf(doc)?.heading || null) : null,
      finished: mark,
    })
  } catch (e) {
    marking.value[doc.id] = false
    toast.error(humanError(e, t('标记失败')))
    return
  }
  // 标记期间列表可能已被刷新换掉：落到当前列表那本，别改脱离界面的旧对象装成功
  const cur = roomList.value.find(d => d.id === doc.id) || doc
  cur.progress_pct = pct
  cur.progress_heading = mark ? (cur.progress_heading || progressOf(doc)?.heading || null) : null
  cur.progress_updated_at = mark ? new Date().toISOString() : null
  doc.progress_heading = cur.progress_heading
  try {
    localStorage.setItem('zhiyu_progress_' + doc.id, JSON.stringify({
      pct, heading: doc.progress_heading, y: 0, ts: Date.now(),
    }))
  } catch (e) { /* 忽略 */ }
  marking.value[doc.id] = false
  toast.success(mark ? t('已标记读完') : t('已移出读完'))
}
const adding = ref({})
const addToRoom = async (doc) => {
  if (adding.value[doc.id] || batchAdding.value || isInRoom(doc)) return
  adding.value[doc.id] = true
  try {
    await api.post('/reading-list', { doc_id: doc.id, source: 'study' })
    selectedAdd.value = selectedAdd.value.filter(id => id !== doc.id)
    await loadRoom()
    toast.success(t('已加入阅览室'))
  } catch (e) { toast.error(humanError(e, t('加入失败'))) }
  adding.value[doc.id] = false
}
const isInRoom = (doc) => roomList.value.some(d => d.id === doc.id)

// 添加笔记弹窗：只列自己的书房笔记（GET /api/docs?scope=mine，不掺广场笔记）
const addOpen = ref(false)
const addQuery = ref('')
const addLoading = ref(false)
const addError = ref('')
let myNotesSeq = 0
const loadMyNotes = async () => {
  const seq = ++myNotesSeq
  addLoading.value = true
  try {
    const res = await api.get('/docs', { params: { scope: 'mine' } })
    if (seq !== myNotesSeq) return
    myNotes.value = Array.isArray(res.data) ? res.data : []
    // 笔记被删/已加入后勾选别留幽灵，批量加入不会对着不存在的篇报错留勾
    const alive = new Set(myNotes.value.map(d => d.id))
    selectedAdd.value = selectedAdd.value.filter(id => alive.has(id) && !isInRoom({ id }))
    addError.value = ''
  } catch (e) {
    if (seq !== myNotesSeq) return
    // 失败不装「没有笔记」：明说重试，已拉到的旧列表留着
    addError.value = netErrorText(e, t('你的笔记没加载出来'))
  }
  if (seq === myNotesSeq) addLoading.value = false
}
const openAdd = async () => {
  addOpen.value = true
  addQuery.value = ''
  addPage.value = 1
  selectedAdd.value = []
  if (!myNotes.value.length || addError.value) loadMyNotes()
}
const addList = computed(() => {
  const q = addQuery.value.trim().toLowerCase()
  return myNotes.value.filter(d => !q ||
    [d.title, d.type].filter(Boolean).join(' ').toLowerCase().includes(q))
})

// 添加弹窗分页（8 篇/页）+ 批量勾选：分页真实切数据，不是假按钮
const ADD_PAGE_SIZE = 8
const addPage = ref(1)
const addTotalPages = computed(() => Math.max(1, Math.ceil(addList.value.length / ADD_PAGE_SIZE)))
const addPageList = computed(() => {
  const page = Math.min(addPage.value, addTotalPages.value)
  return addList.value.slice((page - 1) * ADD_PAGE_SIZE, page * ADD_PAGE_SIZE)
})
watch(addQuery, () => { addPage.value = 1 })
// 批量加入/搜索后总页数变少：当前页夹回最后一页，页码不显示 3/2
watch(addTotalPages, (total) => { if (addPage.value > total) addPage.value = total })
const isSelected = (id) => selectedAdd.value.includes(id)
const toggleSelect = (id) => {
  if (isInRoom({ id })) return
  selectedAdd.value = isSelected(id)
    ? selectedAdd.value.filter(x => x !== id)
    : [...selectedAdd.value, id]
}
const pageSelectable = computed(() => addPageList.value.filter(d => !isInRoom(d)))
const pageAllSelected = computed(() => pageSelectable.value.length > 0 && pageSelectable.value.every(d => isSelected(d.id)))
const togglePageAll = () => {
  if (pageAllSelected.value) {
    const ids = new Set(pageSelectable.value.map(d => d.id))
    selectedAdd.value = selectedAdd.value.filter(id => !ids.has(id))
  } else {
    const ids = new Set(selectedAdd.value)
    pageSelectable.value.forEach(d => ids.add(d.id))
    selectedAdd.value = [...ids]
  }
}
const batchAdding = ref(false)
const batchAdd = async () => {
  const inRoom = new Set(roomList.value.map(d => d.id))
  const ids = selectedAdd.value.filter(id => !inRoom.has(id))
  if (!ids.length || batchAdding.value) return
  batchAdding.value = true
  let ok = 0
  const failedIds = []
  for (const id of ids) {
    try { await api.post('/reading-list', { doc_id: id, source: 'study' }); ok++ } catch (e) { failedIds.push(id) }
  }
  batchAdding.value = false
  // 失败的留勾选可直接重试；中途新勾的不在本批的也保留
  selectedAdd.value = [...failedIds, ...selectedAdd.value.filter(id => !ids.includes(id))]
  await loadRoom()
  if (ok === ids.length) toast.success(t('已加入 {n} 本', { n: ok }))
  else if (ok > 0) toast.warning(t('已加入 {ok} 本，{fail} 本失败', { ok, fail: ids.length - ok }))
  else toast.error(t('加入失败'))
}

// 全局 AI 助手「打开笔记」→ 在阅览室就地打开（去全屏阅读器）；不在阅览室才跳广场
const onAiOpenNote = (e) => {
  const id = e.detail?.id
  const pubId = e.detail?.public_id
  if (!id && !pubId) return
  const doc = roomList.value.find(d => d.id === id) || (pubId ? roomList.value.find(d => d.public_id === pubId) : null)
  if (doc) {
    openDoc(doc)
    toast.success(t('已打开《{title}》', { title: doc.title || '' }))
  } else {
    router.push('/zhiyu/notes/' + (pubId || id))
  }
}
// ── 全局 AI 助手在阅览室的追加/改稿（2026-12-31 学习遗留三）──
// 此前 ai-insert / ai-local-edit / ai-goto-edit / ai-goto-current-edit /
// ai-changed 在阅览室无人监听：AI 说追加/改好了，实际什么都没发生，
// 助手还弹「已插入」假成功。现在接通：作用于正在读的那本
// （currentRead），写本地草稿跳编辑页走红绿 diff 确认，不直接改
// 正式笔记；书架上没有正在读的书时如实报，不假装成功。
const aiTargetDoc = () => currentRead.value || null
const gotoAiDraftEdit = async (buildContent, doneText) => {
  const doc = aiTargetDoc()
  if (!doc) {
    toast.warning(t('阅览室里还没有正在读的笔记，请先打开一篇笔记再让 AI 追加或修改，内容还在 AI 对话里。'))
    return
  }
  let full = null
  try {
    const res = await api.get('/docs/' + doc.id)
    full = res.data
  } catch (e) {
    toast.error(t('这篇笔记没加载出来，AI 的内容还没写进去，请重试。'))
    return
  }
  const content = buildContent(full?.content || '')
  if (content == null) return // buildContent 已如实报错
  try {
    localStorage.setItem('zhiyu_draft_' + doc.id, JSON.stringify({
      title: full.title || doc.title, type: full.type || t('笔记'),
      visibility: full.visibility, content, ts: Date.now(), ai: true,
    }))
  } catch (e) { /* 本地草稿写不进也跳编辑页，编辑页会明说 */ }
  toast.info(doneText)
  router.push('/zhiyu/edit/' + doc.id + '?from=docs')
}
const onAiInsert = (e) => {
  const text = (e.detail?.text || '').trim()
  if (!text) return
  gotoAiDraftEdit(
    (orig) => orig + '\n\n' + text,
    t('AI 的内容已带到编辑页，确认后再保存到这篇笔记。'))
}
const onAiLocalEdit = (e) => {
  const original = (e.detail?.original || '').trim()
  const replacement = (e.detail?.replacement || '').trim()
  if (!original || !replacement) return
  gotoAiDraftEdit((orig) => {
    if (!orig.includes(original)) {
      toast.warning(t('AI 要改的那段原文在这篇笔记里找不到，没有改动，请打开笔记核对后再试。'))
      return null
    }
    return orig.replace(original, replacement)
  }, t('AI 的修改已带到编辑页，确认后再保存。'))
}
const onAiGotoEdit = (e) => {
  const text = (e.detail?.text || '').trim()
  if (!text) return
  gotoAiDraftEdit(() => text,
    t('AI 改好的全文已带到编辑页，确认后再保存。'))
}
const onAiGotoCurrentEdit = () => {
  const doc = aiTargetDoc()
  if (!doc) {
    toast.warning(t('阅览室里还没有正在读的笔记，请先打开一篇笔记再查看 AI 的修改。'))
    return
  }
  router.push('/zhiyu/edit/' + doc.id + '?from=docs')
}
const onAiChanged = () => { if (auth.isLogin) loadRoom() }
const AI_EVENTS = [
  ['zhiyu:ai-open-note', onAiOpenNote],
  ['zhiyu:ai-insert', onAiInsert],
  ['zhiyu:ai-local-edit', onAiLocalEdit],
  ['zhiyu:ai-goto-edit', onAiGotoEdit],
  ['zhiyu:ai-goto-current-edit', onAiGotoCurrentEdit],
  ['zhiyu:ai-changed', onAiChanged],
]
onMounted(() => { AI_EVENTS.forEach(([ev, fn]) => window.addEventListener(ev, fn)) })
onUnmounted(() => { AI_EVENTS.forEach(([ev, fn]) => window.removeEventListener(ev, fn)) })
// 恢复网络/回前台自动刷新当前页（与 App 口径一致），留旧不闪
let offNet = null
onMounted(() => { offNet = onNetRecovered(() => { if (auth.isLogin) { loadRoom(); loadFolders() } }) })
onUnmounted(() => { if (offNet) offNet() })
</script>

<template>
  <div class="room">
    <header class="room-head">
      <h1 class="room-title">{{ $t('阅览室') }}</h1>
      <div class="room-head-right">
        <label class="room-search">
          <AppIcon name="search" />
          <input v-model="searchText" type="search" :aria-label="$t('在桌上找书')" :placeholder="$t('在桌上找书…')" />
        </label>
        <button v-if="auth.isLogin" class="room-add" type="button" @click="openAdd">{{ $t('＋ 添加') }}</button>
      </div>
    </header>

    <div v-if="!auth.isLogin" class="room-empty">
      <AppIcon name="lock" />
      <p>{{ $t('请先登录后使用阅览室') }}</p>
      <button class="room-cta" type="button" @click="router.push('/login')">{{ $t('去登录') }}</button>
    </div>
    <div v-else-if="roomLoading" class="room-empty">
      <p>{{ $t('正在把桌上的书摆好…') }}</p>
    </div>
    <div v-else-if="roomError && !roomList.length" class="room-empty">
      <AppIcon name="book-open" />
      <p>{{ $t('阅览室没加载出来') }}</p>
      <p class="room-empty-sub">{{ roomError }}</p>
      <div class="room-empty-acts">
        <button class="room-cta" type="button" @click="loadRoom">{{ $t('重试') }}</button>
      </div>
    </div>
    <div v-else-if="!roomList.length" class="room-empty">
      <AppIcon name="book-open" />
      <p>{{ $t('阅览室的桌上还是空的') }}</p>
      <p class="room-empty-sub">{{ $t('去笔记广场或书房，把想读的笔记加入阅览室') }}</p>
      <div class="room-empty-acts">
        <button class="room-cta" type="button" @click="router.push('/zhiyu/notes')">{{ $t('去广场逛逛') }}</button>
        <button class="room-cta ghost" type="button" @click="router.push('/zhiyu/admin')">{{ $t('去书房') }}</button>
      </div>
    </div>

    <template v-else>
      <p v-if="foldersError" class="room-stale" role="status">{{ foldersError }}<button type="button" class="room-stale-btn" @click="loadFolders">{{ $t('重试') }}</button></p>
      <p v-if="roomError" class="room-stale" role="status">{{ $t('没刷新成，下面还是之前的内容，可能不是最新的。') }}<button type="button" class="room-stale-btn" @click="loadRoom">{{ $t('重试') }}</button></p>
      <!-- 类型 chips：按桌上书的真实类型分组 -->
      <div v-if="typeOptions.length > 1" class="type-chips">
        <button type="button" class="chip" :class="{ on: !filterType }" @click="setType('')">{{ $t('全部') }} <span>{{ roomList.length }}</span></button>
        <button v-for="t in typeOptions" :key="t.name" type="button" class="chip" :class="{ on: filterType === t.name }" @click="setType(t.name)">{{ t.name === '未分类' ? $t('未分类') : t.name }} <span>{{ t.count }}</span></button>
      </div>

      <!-- 正在读：桌上最大的一本 -->
      <section v-if="currentVisible" class="room-sec">
        <h2 class="room-h">{{ $t('正在读') }}</h2>
        <div class="now-card" tabindex="0" role="button" :aria-label="$t('继续阅读《{title}》', { title: currentVisible.title })" @keydown.enter.prevent.self="openDoc(currentVisible)" @keydown.space.prevent.self="openDoc(currentVisible)" @click="openDoc(currentVisible)">
          <BookCover :doc="currentVisible" size="lg" />
          <div class="now-body">
            <p class="now-title">{{ currentVisible.title }}</p>
            <p class="now-meta">{{ currentVisible.author_nickname || currentVisible.author_username || $t('系统') }} · {{ currentVisible.type || $t('笔记') }}</p>
            <div class="now-bar"><div class="now-fill" :style="{ width: progressPct(currentVisible) + '%' }"></div></div>
            <p class="now-prog">{{ progressText(currentVisible) }}<span v-if="progressPct(currentVisible) > 0"> · {{ $t('已读 {n}%', { n: progressPct(currentVisible) }) }}</span></p>
          </div>
          <span class="now-go">{{ $t('继续阅读 →') }}</span>
          <button class="now-out now-done" type="button" :disabled="marking[currentVisible.id]" :title="$t('手动标记为读完')" :aria-label="$t('把《{title}》标记为读完', { title: currentVisible.title })" @click.stop="toggleFinished(currentVisible, true)">{{ $t('标记读完') }}</button>
          <button class="now-out" type="button" :title="$t('移出阅览室')" :aria-label="$t('把《{title}》移出阅览室', { title: currentVisible.title })" @click.stop="removeFromRoom(currentVisible)">{{ $t('移出') }}</button>
        </div>
      </section>
      <p v-if="noMatchAtAll" class="room-empty-sub">{{ $t('没有匹配「{q}」的书', { q: searchText || filterType }) }}</p>

      <!-- 桌上的书：等读——按文件夹分组（文件夹头 + 本数，点开看书；未分类垫底） -->
      <section v-if="waitingList.length" class="room-sec">
        <h2 class="room-h">{{ $t('桌上的书') }} <span class="room-h-count">{{ $t('{n} 本等读', { n: waitingList.length }) }}</span></h2>
        <div v-for="g in waitingGroups" :key="g.key" class="folder-group">
          <button type="button" class="folder-head" :aria-expanded="isGroupOpen('wait', g.key)" @click="toggleGroup('wait', g.key)">
            <AppIcon name="folder" />
            <span class="folder-name">{{ g.name === '未分类' ? $t('未分类') : g.name }}</span>
            <span class="folder-count">{{ $t('{n} 本', { n: g.docs.length }) }}</span>
            <span class="folder-chev" :class="{ open: isGroupOpen('wait', g.key) }">›</span>
          </button>
          <div v-if="isGroupOpen('wait', g.key)" class="desk-list folder-body">
            <div v-for="d in g.docs" :key="d.id" class="desk-row" tabindex="0" role="button" :aria-label="$t('打开《{title}》', { title: d.title })" @keydown.enter.prevent.self="openDoc(d)" @keydown.space.prevent.self="openDoc(d)" @click="openDoc(d)">
              <BookCover :doc="d" size="sm" />
              <div class="desk-body">
                <p class="desk-title">{{ d.title }}</p>
                <p class="desk-meta">{{ d.author_nickname || d.author_username || $t('系统') }} · {{ d.type || $t('笔记') }}<span v-if="progressPct(d) > 0"> · {{ $t('已读 {n}%', { n: progressPct(d) }) }}</span></p>
                <div v-if="progressPct(d) > 0" class="desk-bar"><div class="desk-fill" :style="{ width: progressPct(d) + '%' }"></div></div>
              </div>
              <span v-if="d.origin_id" class="desk-tag">{{ $t('来自广场') }}</span>
              <button class="desk-done" type="button" :disabled="marking[d.id]" :title="$t('手动标记为读完')" :aria-label="$t('把《{title}》标记为读完', { title: d.title })" @click.stop="toggleFinished(d, true)">{{ $t('✓ 读完') }}</button>
              <button class="desk-out" type="button" :title="$t('移出阅览室')" :aria-label="$t('把《{title}》移出阅览室', { title: d.title })" @click.stop="removeFromRoom(d)"><AppIcon name="x" /></button>
            </div>
          </div>
        </div>
      </section>

      <!-- 读完：云端进度 ≥98% 或手动标记的书；行内可“移出读完”放回桌上；同样按文件夹分组。
           搜索/筛选时读完区无匹配就整区退场，不留一句没有匹配跟上面的结果打架 -->
      <section v-if="!(searchText || filterType) || finishedFiltered.length" class="room-sec">
        <h2 class="room-h">{{ $t('读完') }}</h2>
        <div v-if="finishedFiltered.length">
          <div v-for="g in finishedGroups" :key="g.key" class="folder-group">
            <button type="button" class="folder-head" :aria-expanded="isGroupOpen('done', g.key)" @click="toggleGroup('done', g.key)">
              <AppIcon name="folder" />
              <span class="folder-name">{{ g.name === '未分类' ? $t('未分类') : g.name }}</span>
              <span class="folder-count">{{ $t('{n} 本', { n: g.docs.length }) }}</span>
              <span class="folder-chev" :class="{ open: isGroupOpen('done', g.key) }">›</span>
            </button>
            <div v-if="isGroupOpen('done', g.key)" class="desk-list folder-body">
              <div v-for="d in g.docs" :key="d.id" class="desk-row done" tabindex="0" role="button" :aria-label="$t('打开《{title}》', { title: d.title })" @keydown.enter.prevent.self="openDoc(d)" @keydown.space.prevent.self="openDoc(d)" @click="openDoc(d)">
                <BookCover :doc="d" size="sm" />
                <div class="desk-body">
                  <p class="desk-title">{{ d.title }}</p>
                  <p class="desk-meta">{{ d.author_nickname || d.author_username || $t('系统') }} · {{ d.type || $t('笔记') }} · {{ $t('已读完') }}</p>
                </div>
                <button class="desk-done" type="button" :disabled="marking[d.id]" :title="$t('移出读完，放回桌上')" :aria-label="$t('把《{title}》移出读完', { title: d.title })" @click.stop="toggleFinished(d, false)">{{ $t('移出读完') }}</button>
                <button class="desk-out" type="button" :title="$t('移出阅览室')" :aria-label="$t('把《{title}》移出阅览室', { title: d.title })" @click.stop="removeFromRoom(d)"><AppIcon name="x" /></button>
              </div>
            </div>
          </div>
        </div>
        <div v-else class="fold">
          <button class="fold-row" type="button" @click="finishedOpen = !finishedOpen" :aria-expanded="finishedOpen">
            <span>{{ finishedList.length ? $t('没有匹配「{q}」的已读书', { q: searchText || filterType }) : $t('还没有读完的书') }}</span>
            <span class="fold-chev" :class="{ open: finishedOpen }">›</span>
          </button>
          <p v-if="finishedOpen" class="room-quiet">{{ finishedList.length ? $t('换个类型或清空搜索，就能看到已读完的书。') : $t('一本书读到末尾，就会自动留在这里。') }}</p>
        </div>
      </section>
    </template>

    <!-- 添加笔记弹窗 -->
    <div v-if="addOpen" class="add-mask" @click.self="addOpen = false">
      <div class="add-panel" role="dialog" aria-modal="true" :aria-label="$t('添加到阅览室')" v-trap="() => addOpen = false">
        <h3>{{ $t('＋ 添加到阅览室') }}</h3>
        <p class="add-tip">{{ $t('从我的书房中挑选笔记，加入本次学习的工作台。想用广场笔记？先在广场点「加入书房」。') }}</p>
        <input v-model="addQuery" class="add-search" :aria-label="$t('搜索标题')" :placeholder="$t('搜索标题…')" />
        <div v-if="addLoading && !myNotes.length" class="add-empty">{{ $t('加载中…') }}</div>
        <div v-else-if="addError && !myNotes.length" class="add-empty">{{ addError }}<br /><button type="button" class="room-cta" @click="loadMyNotes">{{ $t('重试') }}</button></div>
        <div v-else-if="!addList.length" class="add-empty">{{ $t('没有匹配的笔记') }}</div>
        <div v-else class="add-list">
          <div v-for="d in addPageList" :key="d.id" class="add-item">
            <button class="add-check" type="button" :class="{ sel: isSelected(d.id) }" :disabled="isInRoom(d)" :aria-label="isInRoom(d) ? $t('《{title}》已在阅览室', { title: d.title }) : $t('勾选《{title}》', { title: d.title })" :aria-pressed="isSelected(d.id)" @click="toggleSelect(d.id)">{{ isSelected(d.id) ? '✓' : '' }}</button>
            <span class="add-title">{{ d.title }}</span>
            <span class="add-meta">{{ d.type }}</span>
            <button
              class="add-btn"
              :class="{ in: isInRoom(d) }"
              :disabled="adding[d.id] || removing[d.id] || batchAdding"
              @click="isInRoom(d) ? removeFromRoom(d) : addToRoom(d)"
            >{{ adding[d.id] ? $t('加入中…') : (isInRoom(d) ? $t('✓ 已加入') : $t('加入')) }}</button>
          </div>
        </div>
        <div v-if="addList.length" class="add-foot">
          <div v-if="addTotalPages > 1" class="add-pager">
            <button type="button" :disabled="addPage <= 1" @click="addPage--">{{ $t('‹ 上一页') }}</button>
            <span>{{ addPage }} / {{ addTotalPages }}</span>
            <button type="button" :disabled="addPage >= addTotalPages" @click="addPage++">{{ $t('下一页 ›') }}</button>
          </div>
          <span v-else class="add-count">{{ $t('{n} 篇笔记', { n: addList.length }) }}</span>
          <div class="add-foot-right">
            <button v-if="pageSelectable.length" type="button" class="add-select-all" @click="togglePageAll">{{ pageAllSelected ? $t('取消全选') : $t('全选本页') }}</button>
            <button v-if="selectedAdd.length" type="button" class="add-batch" :disabled="batchAdding" @click="batchAdd">{{ batchAdding ? $t('加入中…') : $t('批量加入（{n}）', { n: selectedAdd.length }) }}</button>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.room {
  /* 宽屏随 --content-wide 放宽一档（2026-12-29），窄屏仍 880 */
  max-width: var(--content-wide);
  margin: 0 auto;
  /* P1-24：同 Learn.vue——顶部留白 48px → P1-1 token（64px），清 60px 固定顶栏；
     手机 ≤860px 仍走 68px 规则（下方 @media 覆盖，不受影响）。 */
  padding: var(--page-pad-top) 40px 64px;
}
/* 页头：标题在左（App 口径顶部要有标题），搜索 + 添加在右 */
.room-head {
  display: flex; align-items: center; justify-content: space-between; gap: var(--sp-4);
  flex-wrap: wrap;
  margin-bottom: 22px;
}
.room-title { margin: 0; font-family: var(--font-display); font-size: var(--title-lg, 26px); font-weight: var(--fw-bold); color: var(--text1); }
.room-head-right { display: flex; align-items: center; gap: var(--sp-3); flex: 0 1 460px; margin-left: auto; }
.room-search {
  display: flex; align-items: center; gap: var(--sp-2);
  width: 220px; padding: 9px var(--sp-4);
  border: 1px solid var(--border); border-radius: 999px;
  background: var(--card-bg); color: var(--text2);
}
.room-search .app-ic { width: 16px; height: 16px; flex-shrink: 0; }
.room-search input {
  border: none; outline: none; background: transparent;
  width: 100%; min-width: 0; padding: 0;
  font-size: 14px; color: var(--text1);
}
.room-search input::placeholder { color: var(--text2); }
.room-add {
  padding: 9px 18px; border-radius: 999px; cursor: pointer;
  border: 1px solid color-mix(in srgb, var(--brand-1) 45%, transparent);
  background: color-mix(in srgb, var(--brand-1) 10%, transparent);
  color: var(--brand-1); font-size: 14px; font-weight: var(--fw-semi); white-space: nowrap;
}
.room-add:hover { background: color-mix(in srgb, var(--brand-1) 18%, transparent); }

.room-sec { margin-bottom: var(--sp-8); }
.room-sec + .room-sec { border-top: 1px solid var(--hairline, var(--border)); padding-top: 30px; }
/* 区块标题：kicker 式——小号衬线、宽字距、铜棕，后面一条细线拉满（与简报同款） */
.room-h {
  margin: 0 0 var(--sp-4); font-size: 12.5px; font-weight: var(--fw-bold); letter-spacing: .28em; color: var(--brand-1);
  font-family: var(--font-display);
  display: flex; align-items: center; gap: var(--sp-3);
}
.room-h::after { content: ''; flex: 1; height: 1px; background: var(--hairline, var(--border)); }
.room-h-count { letter-spacing: .08em; color: var(--text2); font-weight: 400; }

/* 正在读：上下细线夹住，无底色、无阴影、无圆角（不是卡片墙） */
.now-card {
  display: flex; align-items: center; gap: 18px;
  border-top: 1px solid var(--hairline, var(--border));
  border-bottom: 1px solid var(--hairline, var(--border));
  padding: 22px 2px; cursor: pointer;
}
.now-ic {
  width: 52px; height: 52px; flex-shrink: 0; border-radius: 50%;
  border: 1px solid color-mix(in srgb, var(--brand-1) 55%, transparent);
  color: var(--brand-1);
  display: inline-flex; align-items: center; justify-content: center;
}
.now-ic .app-ic { width: 24px; height: 24px; }
.now-body { flex: 1; min-width: 0; }
.now-title {
  margin: 0 0 6px; font-size: 19px; font-weight: var(--fw-bold); color: var(--text1);
  font-family: var(--font-display);
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.now-card:hover .now-title { color: var(--brand-1); }
.now-meta { margin: 0 0 var(--sp-3); font-size: 13.5px; color: var(--text2); }
.now-bar { height: 6px; background: var(--hairline, var(--border)); border-radius: 3px; overflow: hidden; }
.now-fill { height: 100%; background: var(--brand-1); transition: width .3s ease; }
.now-prog { margin: 10px 0 0; font-size: var(--fs-md); color: var(--text2); }
.now-go { flex-shrink: 0; font-size: 14.5px; font-weight: var(--fw-semi); color: var(--brand-1); white-space: nowrap; }
/* 移出按钮在卡片内部右上角，不再骑在顶边上 */
.now-out {
  flex-shrink: 0; align-self: flex-start; margin-top: var(--sp-1);
  border: 1px solid var(--border); border-radius: 999px;
  background: transparent; color: var(--text2);
  font-size: 11.5px; padding: 3px 10px; cursor: pointer;
}
.now-out:hover { color: var(--brand-1); border-color: var(--brand-1); }
/* 手动标记读完：铜棕描边小 pill，与“移出”并排 */
.now-done { color: var(--brand-1); border-color: color-mix(in srgb, var(--brand-1) 45%, transparent); }
.now-done:hover { background: color-mix(in srgb, var(--brand-1) 10%, transparent); }
.now-done:disabled, .desk-done:disabled { opacity: .5; cursor: default; }
.desk-done {
  flex-shrink: 0; font-size: 11.5px; color: var(--brand-1); white-space: nowrap;
  border: 1px solid color-mix(in srgb, var(--brand-1) 45%, transparent);
  border-radius: 999px; padding: 2px 10px; background: transparent; cursor: pointer;
}
.desk-done:hover { background: color-mix(in srgb, var(--brand-1) 10%, transparent); }

/* P1'-9：正在读封面 76px 宽里塞三行标题 + 科目太挤；科目已在下方 meta 行（作者 · 类型）出现，
   封面里不再重复，标题最多两行，封面略加宽到 84px */
.now-card :deep(.book-cover.size-lg) { width: 84px; height: 108px; }
.now-card :deep(.book-cover .bc-title) { -webkit-line-clamp: 2; font-size: var(--fs-md); }
.now-card :deep(.book-cover .bc-type) { display: none; }

/* 桌上的书：行与行之间只用细线 */
.desk-list { border-top: 1px solid var(--hairline, var(--border)); }
.desk-row {
  display: flex; align-items: center; gap: var(--sp-3);
  padding: 14px 0; border-bottom: 1px solid var(--hairline, var(--border));
  cursor: pointer; position: relative;
}
.desk-ic { color: var(--text2); display: inline-flex; flex-shrink: 0; }
.desk-ic .app-ic { width: 17px; height: 17px; }
.desk-ic.done-ic { color: var(--brand-1); }
.desk-body { flex: 1; min-width: 0; }
.desk-title {
  margin: 0 0 var(--sp-1); font-size: 15.5px; color: var(--text1);
  font-family: var(--font-display);
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.desk-row:hover .desk-title { color: var(--brand-1); }
.desk-row.done .desk-title { color: var(--text2); }
.desk-meta { margin: 0; font-size: 12.5px; color: var(--text2); }
.desk-bar { height: 4px; background: var(--hairline, var(--border)); border-radius: 2px; overflow: hidden; margin-top: var(--sp-2); }
.desk-fill { height: 100%; background: var(--brand-1); }
.desk-tag { flex-shrink: 0; font-size: 11.5px; color: var(--text2); border: 1px solid var(--border); border-radius: 999px; padding: 2px 9px; }
.desk-out {
  flex-shrink: 0; width: 26px; height: 26px; border-radius: 50%;
  border: none; background: transparent; color: var(--text2);
  display: inline-flex; align-items: center; justify-content: center; cursor: pointer;
  opacity: 0; transition: opacity .15s;
}
.desk-out .app-ic { width: 14px; height: 14px; }
.desk-row:hover .desk-out, .desk-row:focus-within .desk-out { opacity: 1; }
.desk-out:hover { color: var(--brand-1); background: color-mix(in srgb, var(--brand-1) 10%, transparent); }

/* 文件夹分组：文件夹头一行（线图标 + 名称 + 本数 + 折叠箭头），点开看里面的书；
   组与组之间只用细线分隔，书行相对文件夹头缩进 8px，显出层级 */
.folder-group { border-top: 1px solid var(--hairline, var(--border)); }
.folder-head {
  display: flex; align-items: center; gap: 10px;
  width: 100%; padding: 13px 2px; cursor: pointer; text-align: left;
  background: transparent; border: none;
}
.folder-head .app-ic { width: 18px; height: 18px; color: var(--brand-1); flex-shrink: 0; }
.folder-name {
  font-size: 15.5px; font-weight: var(--fw-bold); color: var(--text1);
  font-family: var(--font-display);
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.folder-head:hover .folder-name { color: var(--brand-1); }
.folder-count { font-size: 12.5px; color: var(--text2); flex-shrink: 0; white-space: nowrap; }
.folder-chev { margin-left: auto; font-size: var(--fs-xl); line-height: 1; color: var(--brand-1); transition: transform .2s; flex-shrink: 0; }
.folder-chev.open { transform: rotate(90deg); }
.folder-body { border-top: none; }
.folder-body .desk-row { padding-left: var(--sp-2); }

/* 类型 chips：按桌上书的真实类型分组 */
.type-chips { display: flex; flex-wrap: wrap; gap: var(--sp-2); margin-bottom: var(--sp-6); }
.chip {
  padding: 6px 14px; border-radius: 999px; cursor: pointer;
  border: 1px solid var(--border); background: var(--card-bg);
  color: var(--text2); font-size: var(--fs-md);
}
.chip span { margin-left: 2px; font-size: var(--fs-sm); opacity: .75; }
.chip.on {
  border-color: var(--brand-1); color: var(--brand-1); font-weight: var(--fw-semi);
  background: color-mix(in srgb, var(--brand-1) 10%, transparent);
}
.chip.on span { color: var(--brand-1); opacity: 1; }

/* 空“读完”折叠成一行，点开才看说明 */
.fold-row {
  display: flex; align-items: center; justify-content: space-between; gap: var(--sp-3);
  width: 100%; padding: var(--sp-3) 2px; cursor: pointer; text-align: left;
  background: transparent; border: none;
  border-top: 1px solid var(--hairline, var(--border));
  border-bottom: 1px solid var(--hairline, var(--border));
  color: var(--text2); font-size: 13.5px;
}
.fold-chev { font-size: var(--fs-xl); line-height: 1; color: var(--brand-1); transition: transform .2s; }
.fold-chev.open { transform: rotate(90deg); }
.fold .room-quiet { padding-top: 10px; }

.room-quiet { margin: 0; font-size: 13.5px; color: var(--text2); padding: var(--sp-2) 0; }
.room-empty { text-align: center; padding: 72px var(--sp-4); color: var(--text2); }
.room-empty .app-ic { width: 40px; height: 40px; color: var(--brand-1); margin-bottom: var(--sp-3); }
.room-empty p { margin: 0 0 var(--sp-2); font-size: var(--fs-base); color: var(--text1); font-family: var(--font-display); }
.room-stale { margin: 0 0 14px; font-size: 13px; color: var(--text2); }
.room-stale-btn { border: none; background: none; color: var(--brand-1, var(--text1)); font: inherit; cursor: pointer; padding: 2px 4px; text-decoration: underline; }
.room-empty-sub { margin: 0; font-size: 13.5px; color: var(--text2); }
.room-empty-acts { display: flex; gap: var(--sp-3); justify-content: center; margin-top: 20px; }
.room-cta {
  padding: 10px var(--sp-6); border-radius: 999px; cursor: pointer;
  border: none; background: var(--tan-btn, #c08a4e); color: #fff;
  font-size: 14px; font-weight: var(--fw-semi);
}
.room-cta.ghost {
  background: transparent; color: var(--brand-1);
  border: 1px solid color-mix(in srgb, var(--brand-1) 45%, transparent);
}

/* 添加弹窗（沿用旧样式：毛玻璃面板 + 行列表） */
.add-mask {
  position: fixed; inset: 0; z-index: 1200;
  background: var(--overlay-bg);
  display: flex; align-items: center; justify-content: center; padding: 20px;
}
.add-panel {
  width: 520px; max-width: 100%; max-height: 80vh;
  background: var(--bg-soft); border: 1px solid var(--border); border-radius: var(--r-lg);
  padding: 22px var(--sp-6); box-shadow: var(--shadow-1);
  display: flex; flex-direction: column; box-sizing: border-box;
}
.add-panel h3 { margin: 0 0 var(--sp-2); font-size: var(--fs-lg); font-weight: var(--fw-bold); color: var(--text1); font-family: var(--font-display); }
.add-tip { margin: 0 0 14px; font-size: var(--fs-md); line-height: 1.7; color: var(--text2); }
.add-search {
  width: 100%; box-sizing: border-box; padding: 10px 14px; margin-bottom: var(--sp-3);
  border: 1px solid var(--border); border-radius: 999px;
  background: var(--card-bg); color: var(--text1); font-size: 14px; outline: none;
}
.add-search:focus { border-color: color-mix(in srgb, var(--brand-1) 55%, transparent); }
.add-list { overflow-y: auto; display: flex; flex-direction: column; }
.add-empty { padding: 18px 0; text-align: center; color: var(--text2); font-size: 13.5px; }
.add-item {
  display: flex; align-items: center; gap: 10px;
  padding: 11px 2px; border-top: 1px solid var(--hairline, var(--border));
}
.add-title { flex: 1; min-width: 0; font-size: 14.5px; color: var(--text1); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.add-meta { font-size: var(--fs-sm); color: var(--text2); flex-shrink: 0; }
.add-btn {
  flex-shrink: 0; padding: 6px var(--sp-4); border-radius: 999px; cursor: pointer;
  border: 1px solid color-mix(in srgb, var(--brand-1) 45%, transparent);
  background: transparent; color: var(--brand-1); font-size: var(--fs-md);
}
.add-btn.in { background: color-mix(in srgb, var(--brand-1) 12%, transparent); border-color: transparent; }

.add-check {
  width: 20px; height: 20px; flex-shrink: 0; padding: 0;
  border-radius: 6px; border: 1px solid var(--border);
  background: transparent; color: var(--brand-1); font-size: var(--fs-md); line-height: 1;
  display: inline-flex; align-items: center; justify-content: center; cursor: pointer;
}
.add-check.sel { border-color: var(--brand-1); background: color-mix(in srgb, var(--brand-1) 12%, transparent); }
.add-check:disabled { opacity: .35; cursor: default; }
.add-foot {
  display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 10px;
  padding-top: 14px; margin-top: var(--sp-1); border-top: 1px solid var(--hairline, var(--border));
}
.add-foot-right { display: flex; align-items: center; gap: var(--sp-3); margin-left: auto; }
.add-pager { display: flex; align-items: center; gap: 10px; font-size: var(--fs-md); color: var(--text2); }
.add-pager button {
  border: 1px solid var(--border); background: var(--card-bg); color: var(--text1);
  border-radius: 999px; padding: 5px var(--sp-3); cursor: pointer; font-size: var(--fs-md);
}
.add-pager button:disabled { opacity: .4; cursor: default; }
.add-count { font-size: 12.5px; color: var(--text2); }
.add-select-all { background: none; border: none; color: var(--brand-1); font-size: 12.5px; cursor: pointer; padding: 0; }
.add-batch {
  padding: var(--sp-2) 18px; border-radius: 999px; border: none; cursor: pointer;
  background: var(--brand-1); color: #fff; font-size: 13.5px; font-weight: var(--fw-semi);
}
.add-batch:disabled { opacity: .6; cursor: default; }

@media (max-width: 860px) {
  .room { padding: var(--sp-4) var(--sp-4) 80px; /* 顶栏已撤：不再让 52px 固定栏 */ }
  .room-head-right { width: 100%; padding-bottom: 0; }
  .room-search { flex: 1; width: auto; }
  .now-card { flex-wrap: wrap; gap: 14px; }
  .now-body { flex: 1 1 calc(100% - 70px); }
  .now-go { margin-left: 70px; }
  .desk-out { opacity: 1; }
}
</style>
