<script setup>
import { ref, onMounted, onUnmounted, computed, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import api from '@/utils/api.js'
import { toast } from '@/utils/toast.js'
import { useAuthStore } from '@/stores/auth.js'
import AvatarCrop from '@/components/AvatarCrop.vue'
import BookCover from '@/components/BookCover.vue'
import AppIcon from '@/design/AppIcon.vue'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

// 路由参数是对外 key（public_id）；旧数字 id / 用户名链接不再兼容（要新的，不做旧链接解析）
const resolvedId = ref(null)
const uid = computed(() => resolvedId.value)
const isMe = computed(() => auth.isLogin && auth.user?.id === uid.value)
// “我的”枢纽：路由 key 等于登录用户的 public_id 或 id 即为自己的主页
//（isMe 是解析后的数字 id 比对，作为兜底）
const isOwnPage = computed(() => {
  if (!auth.isLogin || !auth.user) return false
  const key = String(route.params.key || '')
  return key === String(auth.user.public_id || '') || key === String(auth.user.id) || isMe.value
})
const isAdminUser = computed(() => auth.user?.role === 'admin' || auth.user?.role === 'moderator')
// 采集：不直接引采集组件，只发一个全局事件，由挂载采集入口的地方响应
const emitCapture = () => { window.dispatchEvent(new CustomEvent('zhiyu:capture')) }
const profile = ref(null)
const tab = ref('notes') // notes | favorites | likes | mine
const noteQuery = ref('')   // 本页笔记搜索
// 笔记 tab 视图切换：grid（封面文件夹格子，默认）/ list（逐条行）；记住选择
const notesView = ref(localStorage.getItem('zhiyu_profile_notes_view') || 'grid')
const setNotesView = (v) => {
  notesView.value = v
  try { localStorage.setItem('zhiyu_profile_notes_view', v) } catch (e) { /* 忽略 */ }
}
const filteredNotes = computed(() => {
  const list = lists.value[tab.value] || []
  const q = noteQuery.value.trim()
  return q ? list.filter(n => (n.title || '').includes(q)) : list
})
const lists = ref({ notes: [], favorites: [], likes: [], mine: [], feed: [] })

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
      key: 'root', name: '未分类', count: unfiled,
      cover: null, doc: { title: '未分类', type: '未分类', cover: null },
      go: '/zhiyu/admin?folder=root',
    })
  }
  tiles.unshift({
    key: 'all', name: '全部笔记', count: mine.length,
    cover: (mine.find((n) => n.cover) || {}).cover || null,
    doc: { title: '全部笔记', type: '全部笔记', cover: (mine.find((n) => n.cover) || {}).cover || null },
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
  if (d === y) return '今天'
  return d.slice(5).replace('-', '月') + '日'
}
const loading = ref(true)
const notFound = ref(false)

// ── 抽屉菜单（仅自己主页）：左上角汉堡打开，点遮罩/左滑/× 关闭；打开时锁住页面滚动
const drawerOpen = ref(false)
const drawerTouchX = ref(null)
const openDrawer = () => {
  drawerOpen.value = true
  try { document.body.style.overflow = 'hidden' } catch (e) { /* 忽略 */ }
}
const closeDrawer = () => {
  drawerOpen.value = false
  try { document.body.style.overflow = '' } catch (e) { /* 忽略 */ }
}
const goDrawer = (to) => { closeDrawer(); if (to) router.push(to) }
const onDrawerTouchStart = (e) => { drawerTouchX.value = e.touches[0]?.clientX ?? null }
const onDrawerTouchEnd = (e) => {
  if (drawerTouchX.value == null) return
  if (drawerTouchX.value - (e.changedTouches[0]?.clientX ?? drawerTouchX.value) > 60) closeDrawer()
  drawerTouchX.value = null
}
watch(drawerOpen, (open, _old, onCleanup) => {
  if (!open) return
  const onKey = (e) => { if (e.key === 'Escape') closeDrawer() }
  window.addEventListener('keydown', onKey)
  onCleanup(() => window.removeEventListener('keydown', onKey))
})
// 顶栏汉堡（MobileHeader，只在自己主页渲染）发全局事件开抽屉；采集同款写法
const onOpenDrawerEvent = () => { if (isOwnPage.value) openDrawer() }
onMounted(() => window.addEventListener('zhiyu:open-profile-drawer', onOpenDrawerEvent))
onUnmounted(() => window.removeEventListener('zhiyu:open-profile-drawer', onOpenDrawerEvent))

// ── 阅读热力图（/api/user/heatmap，90 天逐日秒数；他人主页传 ?uid= 看 TA 的）──
//    MeStats 的口径原样复用（分钟分档 lv0–4），这里按周排成 GitHub 式月历。
const heatRaw = ref([])
const loadHeat = async () => {
  try {
    const h = await api.get('/user/heatmap', { params: { uid: uid.value } })
    heatRaw.value = h.data?.data || []
  } catch (e) { heatRaw.value = [] }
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
    return pd && pd.getMonth() === d.getMonth() ? '' : (d.getMonth() + 1) + '月'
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
  return `${parseInt(m, 10)}月${parseInt(d, 10)}日`
}
const showHeatTip = (e, d) => {
  const card = heatCard.value
  const el = e.currentTarget
  if (!card || !el) return
  const cr = card.getBoundingClientRect()
  const r = el.getBoundingClientRect()
  const x = Math.max(56, Math.min(cr.width - 56, r.left - cr.left + r.width / 2))
  heatTip.value = { x, y: r.top - cr.top - 8, text: `${fmtHeatDate(d.date)} · ${d.minutes > 0 ? '阅读 ' + d.minutes + ' 分钟' : '未阅读'}` }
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
const earnedTiers = ref(0)
const totalTiers = ref(0)
const expandedBadge = ref(null)
const loadAchievements = async () => {
  try {
    const r = await api.get('/achievements')
    achievements.value = r.data?.achievements || []
    earnedTiers.value = r.data?.earned_tiers ?? 0
    totalTiers.value = r.data?.total_tiers ?? 0
    const newly = r.data?.newly || []
    if (newly.length) {
      toast.success('获得新徽章：' + newly.map(n => n.name + '·' + n.label).join('、'))
    }
  } catch (e) { /* 忽略：徽章墙不渲染，不编数据 */ }
}

// 我的枢纽计数：笔记（profile 已有 total_notes/public_notes）、文件夹数、连续复习天数
// —— 均来自已有接口，不新增后端；任一失败就只显示能拿到的一段，不编数据
const folderCount = ref(null)
const folders = ref([]) // 文件夹树（/folders），供「笔记」tab 的封面文件夹格子用
const streak = ref(null)
const notesCount = computed(() => profile.value?.total_notes ?? profile.value?.public_notes ?? 0)
const loadHubCounts = async () => {
  try {
    const r = await api.get('/folders')
    folders.value = Array.isArray(r.data) ? r.data : []
    const countNodes = (nodes) => (nodes || []).reduce((s, n) => s + 1 + countNodes(n.children), 0)
    folderCount.value = countNodes(r.data)
  } catch (e) { /* 忽略：不显示文件夹数 */ }
  try {
    const r = await api.get('/review/stats')
    streak.value = r.data.streak ?? null
  } catch (e) { /* 忽略：不显示连续天数 */ }
}

const loadProfile = async () => {
  loading.value = true
  notFound.value = false
  try {
    if (uid.value == null) {
      const key = route.params.key
      if (!key) { notFound.value = true; loading.value = false; return }
      const kr = await api.get('/users/by-key/' + encodeURIComponent(key))
      resolvedId.value = kr.data.id
    }
    const res = await api.get('/users/' + uid.value)
    profile.value = res.data
    // 预加载所有标签页列表，标签计数初始即为真实值（否则点赞/收藏等初始显示 0）
    const tabs = ['notes', 'favorites', 'likes', 'feed']
    if (isMe.value) tabs.push('mine')
    await Promise.all(tabs.map(loadTab))
    if (isMe.value) loadHubCounts()
    if (isMe.value) loadAchievements()
    loadHeat()
  } catch (e) {
    if (e.response?.status === 404) notFound.value = true
    else notFound.value = true // 其它错误同样进入错误态，避免渲染空 profile
  }
  loading.value = false
}

const loadTab = async (t) => {
  const map = {
    notes: `/users/${uid.value}/notes?scope=public`,
    favorites: `/users/${uid.value}/favorites`,
    likes: `/users/${uid.value}/likes`,
    mine: `/users/${uid.value}/notes?scope=mine`,
    feed: `/feed?user_id=${uid.value}`,
  }
  try {
    const res = await api.get(map[t])
    lists.value[t] = res.data
  } catch (e) { lists.value[t] = [] }
}

const switchTab = (t) => { tab.value = t; loadTab(t) }
const feedIcon = (f) => ({ doc: 'doc', like: 'like', favorite: 'star', comment: 'chat', user: 'user' }[f.type] || 'sparkles')
const feedText = (f) => {
  const t = f.doc_title ? `《${String(f.doc_title).slice(0, 16)}》` : ''
  return { doc: `发布了笔记 ${t}`, like: `点赞了笔记 ${t}`, favorite: `收藏了笔记 ${t}`, comment: `评论了笔记 ${t}`, user: '加入了知屿' }[f.type] || ''
}
const openNote = (id) => router.push('/zhiyu/notes/' + id)

// ── 单向关注 / 消息 ──
const toggleFollow = async () => {
  if (!auth.isLogin) { ElMessage.warning('请先登录'); return }
  try {
    const res = await api.post('/follows/toggle', { user_id: uid.value })
    profile.value.is_following = res.data.following
    profile.value.followers_count = res.data.followers_count
  } catch (e) { ElMessage.error(e.response?.data?.error || '操作失败') }
}
const openChat = () => { router.push('/zhiyu/messages?with=' + (profile.value.public_id || uid.value)) }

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
  try {
    const res = await auth.uploadAvatar(file)
    profile.value.avatar = res.avatar
    ElMessage.success('头像已更新')
  } catch (err) { ElMessage.error(err.response?.data?.error || '上传失败') }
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
    ElMessage.success('背景已更新')
  } catch (err) { ElMessage.error(err.response?.data?.error || '上传失败') }
  e.target.value = ''
}

const fmtSeconds = (s) => {
  if (!s) return '0 分钟'
  return Math.floor(s / 60) + ' 分钟'
}
// 加入年月：'2026-08-01 12:00:00' → '2026年8月'
const joinYear = (ts) => {
  if (!ts) return ''
  const m = String(ts).slice(0, 7).split('-')
  return m.length === 2 ? m[0] + '年' + Number(m[1]) + '月' : ''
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
    ElMessage.success('背景已应用')
  } catch (e) { ElMessage.error(e.response?.data?.error || '应用失败') }
}
const resetCover = async () => {
  try {
    await api.post('/user/cover/reset')
    profile.value.cover = null
    if (auth.user) { auth.user.cover = null; localStorage.setItem('kb_user', JSON.stringify(auth.user)) }
    loadCovers()
    ElMessage.success('已恢复初始背景')
  } catch (e) { ElMessage.error('恢复失败') }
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
  ElMessage.success('我的 ID 已复制: ' + id)
}

onMounted(loadProfile)

// 同一组件内路由参数变化（user/xxx -> user/yyy）时重新加载，否则页面停留旧用户数据
watch(() => route.params.key, () => {
  resolvedId.value = null
  folderCount.value = null
  streak.value = null
  loading.value = true
  loadProfile()
})
</script>

<template>
  <div class="profile-page">
    <div v-if="loading" class="center">加载中…</div>
    <div v-else-if="notFound || !profile" class="center">用户不存在或加载失败</div>

    <div v-else>
    <!-- 全幅头：背景整张铺满到边缘（暖纸底上的暖色渐变/封面图），不再是浮着的白卡片；
         左上角汉堡开抽屉（仅自己主页），统计数字点开关注/粉丝独立列表页 -->
    <div class="profile-hero" :class="{ 'is-me': isMe, 'has-cover': !!profile.cover }" :style="profile.cover ? { backgroundImage: 'url(' + profile.cover + ')' } : {}">
      <div class="hero-top">
        <button v-if="isOwnPage" class="hero-burger" type="button" aria-label="打开菜单" @click="openDrawer"><AppIcon name="menu" /></button>
        <span class="hero-top-spacer"></span>
        <button v-if="isMe" class="cover-edit" @click="bgOpen = true; loadCovers()"><AppIcon name="image" /> 背景</button>
      </div>
      <div class="hero-main">
        <div class="avatar-wrap">
          <div class="avatar-big" :class="{ clickable: profile.avatar }" @click="profile.avatar && (viewAvatar = true)" data-tip="点击查看大图">
            <img v-if="profile.avatar" :src="profile.avatar" alt="avatar" />
            <span v-else>{{ (profile.nickname || profile.username || '?').slice(0, 1) }}</span>
          </div>
          <label v-if="isMe" class="avatar-edit" data-tip="更换头像">
            换
            <input type="file" accept="image/*" hidden @change="onAvatarChange" />
          </label>
        </div>
        <h2 class="nickname">
          {{ profile.nickname || profile.username }}
          <span v-if="profile.level" class="lv-badge" :data-tip="profile.level.title + ' · ' + profile.level.score + ' 经验'">LV.{{ profile.level.level }}</span>
          <span v-if="profile.role === 'admin' || profile.role === 'moderator'" class="role-admin-badge">管理员</span>
          <span v-if="profile.badge === 'scholar'" class="badge-scholar" data-tip="学霸徽章"><AppIcon name="award" /> 学霸</span>
        </h2>
        <p v-if="profile.level && isMe" class="level-line">{{ profile.level.title }} · {{ profile.level.score }} 经验<span v-if="profile.level.next_at">，再攒 {{ profile.level.next_at - profile.level.score }} 到下一级</span></p>
        <div v-if="isMe" class="my-id" data-tip="点击复制我的 ID" @click="copyId">ID: {{ profile.username }} <AppIcon name="copy" /></div>
        <p v-if="profile.bio" class="bio">{{ profile.bio }}</p>
        <p v-if="profile.interests" class="interests"><AppIcon name="target" /> {{ profile.interests }}</p>
        <!-- 统计：笔记 / 关注 / 粉丝 / 获赞；关注与粉丝点开独立列表页 -->
        <div class="hero-stats">
          <button type="button" class="hstat" @click="scrollToTabs"><b>{{ isMe ? notesCount : profile.public_notes }}</b><span>笔记</span></button>
          <button type="button" class="hstat" @click="goFollows('following')"><b>{{ profile.following_count ?? 0 }}</b><span>关注</span></button>
          <button type="button" class="hstat" @click="goFollows('followers')"><b>{{ profile.followers_count ?? 0 }}</b><span>粉丝</span></button>
          <span class="hstat"><b>{{ profile.received_likes ?? 0 }}</b><span>获赞</span></span>
        </div>
        <p v-if="isMe" class="hero-sub">
          <span v-if="folderCount !== null">{{ folderCount }} 个文件夹</span>
          <span v-if="streak !== null">{{ streak }} 天连续复习</span>
          <span v-if="profile.created_at">{{ joinYear(profile.created_at) }}加入</span>
        </p>
        <div v-if="!isMe" class="hero-actions">
          <button class="follow-btn" :class="{ on: profile.is_following }" @click="toggleFollow">{{ profile.is_following ? '✓ 已关注' : '+ 关注' }}</button>
          <button class="msg-btn" @click="openChat"><AppIcon name="mail" /> 消息</button>
        </div>
      </div>
    </div>

      <div class="profile-wrap" :class="{ 'is-me': isMe }">
      <div class="profile-main-col">
      <!-- 成就徽章墙（P2-27）：仅自己主页；已获得亮色、未获得灰色；点开看档位与进度 -->
      <div v-if="isMe && achievements.length" class="ach-card">
        <div class="ach-head">
          <span class="ach-title"><AppIcon name="award" /> 成就</span>
          <span class="ach-count">已获得 {{ earnedTiers }} / {{ totalTiers }}</span>
        </div>
        <div class="ach-grid">
          <button v-for="a in achievements" :key="a.key" type="button" class="ach-item"
                  :class="{ locked: a.tier === 0, 'tier-1': a.tier === 1, 'tier-2': a.tier === 2, 'tier-3': a.tier === 3 }"
                  @click="expandedBadge = expandedBadge === a.key ? null : a.key">
            <span class="ach-ic"><AppIcon :name="a.icon" /></span>
            <span class="ach-name">{{ a.name }}</span>
            <span class="ach-tier">{{ a.tier ? ['', '铜', '银', '金'][a.tier] : '未获得' }}</span>
            <span class="ach-prog">{{ a.next ? a.metric + ' / ' + a.next.threshold + ' ' + a.unit : '已满级' }}</span>
          </button>
        </div>
        <div v-if="expandedBadge" class="ach-detail">
          <template v-for="a in achievements" :key="'d-' + a.key">
            <div v-if="a.key === expandedBadge" class="ach-detail-body">
              <div class="ach-detail-title">{{ a.name }} · {{ a.description }}</div>
              <div v-for="t in a.tiers" :key="t.tier" class="ach-tier-row">
                <span class="ach-tier-dot" :class="{ got: t.earned }">{{ t.label }}</span>
                <span>{{ t.threshold }} {{ a.unit }}</span>
                <span class="ach-tier-state">{{ t.earned ? ('已达成 · ' + (t.achieved_at || '').slice(0, 10)) : '未达成' }}</span>
              </div>
              <div v-if="a.next" class="ach-detail-next">下一档：{{ a.next.label }}，还差 {{ a.next.remaining }} {{ a.unit }}</div>
              <div v-else class="ach-detail-next">已达成全部档位</div>
            </div>
          </template>
        </div>
      </div>


      <!-- 热力图只在学习统计页（/zhiyu/user/stats）展示，这里不重复；连续天数只留计数行里的数字 -->
      <!-- 阅读足迹：学习统计页的热力图搬到这里重做——按周排的月历格子、铜色深浅、月份标签、图例；
           口径与 MeStats 完全一致（/api/user/heatmap 90 天逐日秒数），他人主页传 ?uid= 看 TA 的 -->
      <section class="heat-card" ref="heatCard">
        <div class="heat-head">
          <span class="heat-title"><AppIcon name="chart" /> 阅读足迹</span>
          <span class="heat-side">
            <span v-if="streak !== null" class="heat-streak"><AppIcon name="flame" /> 连续阅读 {{ streak }} 天</span>
            <button v-if="isMe" class="heat-more" type="button" @click="$router.push('/zhiyu/user/stats')">完整统计 ›</button>
          </span>
        </div>
        <p class="heat-meta">近 90 天 · 有阅读 {{ heatActiveDays }} 天 · 共 {{ heatTotalMinutes }} 分钟</p>
        <div v-if="heatActiveDays === 0" class="heat-empty">还没有阅读记录，读一篇笔记就开始留下足迹</div>
        <div class="heat-grid-wrap" @mouseleave="heatTip = null">
          <div class="heat-labels">
            <span v-for="(w, i) in heatWeeks.weeks" :key="i" class="heat-label">{{ heatWeeks.labels[i] }}</span>
          </div>
          <div class="heat-grid">
            <div v-for="(w, i) in heatWeeks.weeks" :key="i" class="heat-col">
              <span v-for="(d, j) in w" :key="j" class="heat-dot" :class="d ? 'lv' + d.level : 'blank'" @mouseenter="(e) => d && showHeatTip(e, d)" @click="(e) => d && showHeatTip(e, d)"></span>
            </div>
          </div>
        </div>
        <div v-if="heatTip" class="heat-tip" :style="{ left: heatTip.x + 'px', top: heatTip.y + 'px' }">{{ heatTip.text }}</div>
        <div class="heat-legend"><span>少</span><i class="heat-dot lv0" /><i class="heat-dot lv1" /><i class="heat-dot lv2" /><i class="heat-dot lv3" /><i class="heat-dot lv4" /><span>多</span></div>
      </section>

      <!-- 标签页 -->
      <div class="tabs-row">
        <div class="tabs-btns">
          <button class="tab" :class="{ on: tab === 'notes' }" @click="switchTab('notes')">笔记 {{ lists.notes.length }}</button>
          <button class="tab" :class="{ on: tab === 'favorites' }" @click="switchTab('favorites')">收藏 {{ lists.favorites.length }}</button>
          <button class="tab" :class="{ on: tab === 'likes' }" @click="switchTab('likes')">点赞 {{ lists.likes.length }}</button>
          <button v-if="isMe" class="tab" :class="{ on: tab === 'mine' }" @click="switchTab('mine')">私密 {{ lists.mine.length }}</button>
          <button class="tab" :class="{ on: tab === 'feed' }" @click="switchTab('feed')">动态 {{ lists.feed.length }}</button>
        </div>
        <div class="tabs-side">
          <div v-if="tab === 'notes' && isMe" class="view-toggle" role="group" aria-label="视图切换">
            <button type="button" :class="{ on: notesView === 'grid' }" @click="setNotesView('grid')">格子</button>
            <button type="button" :class="{ on: notesView === 'list' }" @click="setNotesView('list')">列表</button>
          </div>
          <input v-if="tab !== 'feed'" v-model="noteQuery" class="tabs-search" placeholder="搜索本页笔记…" />
          <button v-if="isMe" class="p-btn new-note" @click="$router.push('/zhiyu/edit')"><AppIcon name="pen" /> 发布笔记</button>
        </div>
      </div>

      <div v-if="tab !== 'feed' && lists[tab].length === 0" class="center empty">这里还空空的</div>
      <div v-else-if="tab !== 'feed' && filteredNotes.length === 0" class="center empty">没有匹配「{{ noteQuery }}」的笔记</div>
      <div v-if="tab === 'feed'" class="feed-list">
        <div v-if="lists.feed.length === 0" class="center empty">TA 还没有动态</div>
        <div v-for="(f, i) in lists.feed" :key="i" class="feed-item" @click="f.doc_id && openNote(f.doc_public_id || f.doc_id)">
          <span class="feed-ic"><AppIcon :name="feedIcon(f)" /></span>
          <span class="feed-txt">{{ feedText(f) }}</span>
          <span class="feed-time">{{ String(f.ts || '').slice(0, 16) }}</span>
        </div>
      </div>
      <!-- 自己主页的「笔记」tab：默认封面文件夹格子（不逐条列全部笔记，那是书房的事）；可切列表逐条看 -->
      <div v-if="tab === 'notes' && isMe && folderTiles && notesView === 'grid'" class="folder-grid">
        <div v-for="t in folderTiles" :key="t.key" class="folder-tile" @click="$router.push(t.go)">
          <BookCover :doc="t.doc" size="lg" />
          <p class="folder-name">{{ t.name }}</p>
          <p class="folder-count">{{ t.count }} 篇</p>
        </div>
      </div>
      <!-- 其它 tab / 别人主页：信息密度更高的行（封面 + 标题 + 摘要 + 日期 + 计数） -->
      <div v-else-if="tab !== 'feed'" class="note-list">
        <div v-for="n in filteredNotes" :key="n.id" class="note-row" @click="openNote(n.public_id || n.id)">
          <BookCover :doc="n" size="sm" />
          <div class="note-row-body">
            <div class="note-row-top">
              <span class="type-badge">{{ n.type }}</span>
              <span class="vis" v-if="tab === 'mine'">{{ n.visibility === 'public' ? '公开' : '私密' }}</span>
              <span class="note-row-date">{{ fmtDate(n.updated_at || n.created_at) }}</span>
            </div>
            <h3 class="note-row-title">{{ n.title }}</h3>
            <p v-if="firstLine(n)" class="note-row-excerpt">{{ firstLine(n) }}</p>
            <div class="card-stats">
              <span><AppIcon name="like" /> {{ n.likes_count }}</span>
              <span><AppIcon name="star" :filled="true" /> {{ n.favorites_count }}</span>
              <span><AppIcon name="chat" /> {{ n.comments_count }}</span>
            </div>
          </div>
        </div>
      </div>
      </div>

      <!-- 右侧栏：他人主页显示 TA 的最新公开笔记 / 关于 TA；自己主页不放关注列表（头区数字点开独立列表页），右侧栏隐藏 -->
      <aside v-if="!isMe" class="profile-aside">
        <template>
          <div class="as-card">
            <div class="as-head"><span class="as-title"><AppIcon name="book" /> TA 的最新公开笔记</span></div>
            <div v-if="!lists.notes.length" class="as-empty">TA 还没有公开笔记</div>
            <div v-for="n in lists.notes.slice(0, 6)" :key="n.id" class="as-note" @click="openNote(n.public_id || n.id)">
              <span class="as-note-type">{{ n.type }}</span>
              <span class="as-note-title">{{ n.title }}</span>
              <span class="as-note-meta"><AppIcon name="like" /> {{ n.likes_count || 0 }} · <AppIcon name="chat" /> {{ n.comments_count || 0 }}</span>
            </div>
          </div>
          <div class="as-card">
            <div class="as-head"><span class="as-title"><AppIcon name="user" /> 关于 TA</span></div>
            <div class="as-bio">{{ profile.bio || '这个人很懒，什么也没写' }}</div>
            <div class="as-meta">
              <span v-if="profile.created_at"><AppIcon name="clock" /> {{ joinYear(profile.created_at) }} 加入</span>
              <span><AppIcon name="coin" /> {{ profile.points || 0 }} 知屿币</span>
              <span><AppIcon name="clock" /> 阅读 {{ fmtSeconds(profile.read_seconds) }}</span>
              <span v-if="profile.interests"><AppIcon name="target" /> {{ profile.interests }}</span>
            </div>
          </div>
        </template>
      </aside>
    </div>
    </div>

    <!-- 侧边抽屉（仅自己主页）：左上角汉堡打开；头像+名字+简介在顶，设置放最底部；点遮罩/左滑/Esc/× 关闭 -->
    <div v-if="isOwnPage && drawerOpen && profile" class="drawer-mask" @click="closeDrawer"></div>
    <aside v-if="isOwnPage && profile" class="drawer" :class="{ open: drawerOpen }" aria-label="我的菜单"
           @touchstart="onDrawerTouchStart" @touchend="onDrawerTouchEnd">
      <div class="drawer-head">
        <span class="drawer-avatar"><img v-if="profile.avatar" :src="profile.avatar" alt="" /><span v-else>{{ (profile.nickname || profile.username || '?').slice(0, 1) }}</span></span>
        <div class="drawer-id">
          <b>{{ profile.nickname || profile.username }}</b>
          <span>{{ profile.bio || '这个人很懒，什么也没写' }}</span>
        </div>
        <button class="drawer-close" type="button" aria-label="关闭菜单" @click="closeDrawer"><AppIcon name="x" /></button>
      </div>
      <nav class="drawer-nav">
        <button type="button" @click="goDrawer('/zhiyu/edit-profile')"><AppIcon name="pen" /><span>编辑资料</span><i>›</i></button>
        <button type="button" @click="goDrawer('/zhiyu/admin')"><AppIcon name="book" /><span>书房</span><i>›</i></button>
        <button type="button" @click="goDrawer('/zhiyu/user/favorites')"><AppIcon name="star" /><span>收藏</span><i>›</i></button>
        <button type="button" @click="goDrawer('/zhiyu/messages')"><AppIcon name="chat" /><span>消息</span><i>›</i></button>
        <button type="button" @click="goDrawer('/zhiyu/activity')"><AppIcon name="refresh" /><span>动态</span><i>›</i></button>
        <button type="button" @click="goDrawer('/zhiyu/mall')"><AppIcon name="bag" /><span>商城</span><i>›</i></button>
        <button type="button" @click="closeDrawer(); emitCapture()"><AppIcon name="pen" /><span>采集</span><i>›</i></button>
        <button type="button" @click="goDrawer('/zhiyu/user/stats')"><AppIcon name="chart" /><span>学习统计</span><i>›</i></button>
        <button type="button" @click="goDrawer('/zhiyu/docs')"><AppIcon name="book-open" /><span>阅览室</span><i>›</i></button>
        <button v-if="isAdminUser" type="button" @click="goDrawer('/zhiyu/admin-panel')"><AppIcon name="shield" /><span>管理后台</span><i>›</i></button>
      </nav>
      <div class="drawer-foot">
        <button type="button" @click="goDrawer('/zhiyu/settings')"><AppIcon name="settings" /><span>设置</span><i>›</i></button>
      </div>
    </aside>

    <!-- 更换背景面板 -->
    <div v-if="bgOpen" class="modal-mask" @click.self="bgOpen = false">
      <div class="modal bg-modal">
        <h3>更换背景</h3>
        <div class="bg-section">
          <div class="bg-sec-title">默认方案</div>
          <div class="cover-grid">
            <div
              v-for="p in PRESETS" :key="p.name"
              class="cover-thumb"
              :class="{ on: p.cover === null ? !profile.cover : profile.cover === p.cover }"
              :style="p.cover ? { backgroundImage: 'url(' + p.cover + ')' } : {}"
              @click="p.cover ? applyCover(p.cover) : resetCover()"
            >
              <span v-if="!p.cover" class="cover-thumb-default">▦</span>
              <span class="cover-thumb-name">{{ p.name }}</span>
            </div>
          </div>
        </div>
        <div v-if="coverList.length" class="bg-section">
          <div class="bg-sec-title">历史背景</div>
          <div class="cover-grid">
            <div
              v-for="(h, i) in coverList" :key="i"
              class="cover-thumb"
              :class="{ on: h.current }"
              :style="{ backgroundImage: 'url(' + h.cover + ')' }"
              @click="applyCover(h.cover)"
            ></div>
          </div>
        </div>
        <div class="modal-actions">
          <button class="cancel" @click="bgOpen = false">取消</button>
          <label class="save upload-bg">上传新背景<input type="file" accept="image/*" hidden @change="onCoverChange" /></label>
        </div>
      </div>
    </div>

    <!-- 查看大头像 -->
    <div v-if="viewAvatar && profile.avatar" class="avatar-view" @click="viewAvatar = false">
      <img :src="profile.avatar" alt="avatar" />
    </div>

    <!-- 头像裁剪 -->
    <AvatarCrop :visible="cropVisible" :file="cropFile" @done="onCropDone" @close="cropVisible = false" />
  </div>
</template>

<style scoped>
.profile-page { min-height: 100vh; padding: 92px 24px 60px; box-sizing: border-box; overflow-x: hidden; /* 防横向滚动导致弹窗视觉偏移 */ }
/* 移动端：页面左右边距收窄，与其他页面一致 */
@media (max-width: 640px) {
  .profile-page { padding: 84px 14px 50px; }
}
.center { text-align: center; color: var(--text2); padding: 80px 0; }
.profile-wrap {
  max-width: 1060px; margin: 0 auto;
  display: grid; grid-template-columns: minmax(0, 1fr) 280px; gap: 18px;
  align-items: start;
}
.profile-main-col { min-width: 0; display: flex; flex-direction: column; gap: 16px; }
.profile-aside { display: flex; flex-direction: column; gap: 16px; }
.as-card { background: var(--card-bg); border: 1px solid var(--border); border-radius: 16px; padding: 14px 16px; }
.as-head { display: flex; align-items: center; justify-content: space-between; margin-bottom: 10px; }
.as-title { font-size: 13.5px; font-weight: 700; color: var(--text1); display: inline-flex; align-items: center; gap: 6px; }
.as-title .app-ic { width: 14px; height: 14px; color: var(--brand-1); }
.as-empty { font-size: 12.5px; color: var(--text2); padding: 10px 0; }
.as-note {
  display: flex; align-items: center; gap: 10px; padding: 8px 0; cursor: pointer;
  border-radius: 10px; transition: background .15s; border-bottom: 1px solid color-mix(in srgb, var(--border) 55%, transparent);
}
.as-note:last-child { border-bottom: none; }
.as-note:hover { background: color-mix(in srgb, var(--brand-1) 7%, transparent); }
.as-note-type {
  flex-shrink: 0; font-size: 10.5px; color: #6366f1; background: #eef2ff;
  border-radius: 999px; padding: 2px 8px;
}
.as-note-title { flex: 1; min-width: 0; font-size: 12.5px; color: var(--text1); overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.as-note-meta { flex-shrink: 0; font-size: 11px; color: var(--text2); }
.as-bio { font-size: 12.5px; color: var(--text2); line-height: 1.7; margin-bottom: 8px; }
.as-meta { display: flex; flex-direction: column; gap: 5px; font-size: 12px; color: var(--text2); }
.as-meta span { display: inline-flex; align-items: center; gap: 5px; }
.as-meta .app-ic { width: 13px; height: 13px; }
.as-note-meta { display: inline-flex; align-items: center; gap: 3px; }
.as-note-meta .app-ic { width: 12px; height: 12px; }
.follow-btn {
  padding: 8px 22px; border-radius: 999px; cursor: pointer;
  border: 1px solid color-mix(in srgb, var(--brand-1) 55%, transparent);
  background: transparent; color: var(--brand-1);
  font-size: 13px; font-weight: 600; transition: all .18s;
  backdrop-filter: blur(4px);
}
.follow-btn:hover { background: color-mix(in srgb, var(--brand-1) 12%, transparent); }
.follow-btn.on {
  background: color-mix(in srgb, var(--brand-1) 16%, transparent);
  color: var(--brand-1);
  border-color: color-mix(in srgb, var(--brand-1) 42%, transparent);
}
.follow-btn.sm { padding: 4px 14px; font-size: 12px; }
.p-btn {
  padding: 9px 20px; border-radius: 999px; cursor: pointer;
  border: 1px solid var(--border); background: var(--btn-bg);
  color: var(--text1); font-size: 13.5px; font-weight: 600; transition: all .18s;
  display: inline-flex; align-items: center; gap: 5px;
  white-space: nowrap; flex: 0 0 auto;
}
.p-btn .app-ic { width: 15px; height: 15px; }
.p-btn:hover { color: var(--brand-1); border-color: color-mix(in srgb, var(--brand-1) 50%, transparent); }
/* 移动端：主按钮收紧一档，文字链接排一行 */
@media (max-width: 640px) {
  .p-btn { padding: 8px 16px; font-size: 13px; }
  .pam-links { gap: 13px; font-size: 12px; }
}
.msg-btn {
  padding: 9px 22px; border-radius: 999px; cursor: pointer;
  border: 1px solid var(--border); background: var(--btn-bg);
  color: var(--text1); font-size: 13.5px; font-weight: 600; transition: all .18s;
  display: inline-flex; align-items: center; gap: 5px;
}
.msg-btn .app-ic { width: 15px; height: 15px; }
.msg-btn:hover { color: var(--brand-1); border-color: color-mix(in srgb, var(--brand-1) 50%, transparent); }
@media (max-width: 900px) { .profile-wrap { grid-template-columns: minmax(0, 1fr); } }

.avatar-wrap { position: relative; display: inline-block; }
.avatar-big {
  width: 72px; height: 72px; border-radius: 50%;
  border: 3px solid var(--bg);
  background: linear-gradient(135deg, var(--brand-1), var(--brand-2));
  color: #fff; font-size: 28px;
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
  color: var(--text2); font-size: 11px; cursor: pointer;
  display: flex; align-items: center; justify-content: center;
}
.nickname { font-size: 21px; font-weight: 800; margin: 10px 0 4px; color: var(--text1); display: flex; align-items: center; gap: 10px; }
.level-line { margin: 0 0 8px; font-size: 12.5px; color: var(--brand-1); font-weight: 600; }
.badge-scholar {
  font-size: 11.5px; font-weight: 700;
  padding: 3px 10px; border-radius: 999px;
  color: var(--brand-1);
  background: color-mix(in srgb, var(--brand-1) 12%, transparent);
  border: 1px solid color-mix(in srgb, var(--brand-1) 45%, transparent);
  mix-blend-mode: normal; /* 防止继承父级 difference 混合导致颜色失真 */
  margin-left: 8px;
  display: inline-flex; align-items: center; gap: 4px; white-space: nowrap;
}
.badge-scholar .app-ic { width: 12px; height: 12px; }
.role-admin-badge {
  font-size: 11.5px; font-weight: 700;
  padding: 3px 10px; border-radius: 999px;
  color: var(--brand-1);
  background: color-mix(in srgb, var(--brand-1) 12%, transparent);
  border: 1px solid color-mix(in srgb, var(--brand-1) 45%, transparent);
  mix-blend-mode: normal; /* 防止继承父级 difference 混合导致颜色失真 */
  white-space: nowrap;
}

/* ── 成就徽章墙（P2-27）：线条图标 + 铜棕，数字不换行 ── */
.ach-card { background: var(--card-bg); border: 1px solid var(--border); border-radius: 18px; padding: 14px 16px; margin-bottom: 16px; }
.ach-head { display: flex; justify-content: space-between; align-items: baseline; margin-bottom: 12px; }
.ach-title { display: inline-flex; align-items: center; gap: 6px; font-size: 14px; font-weight: 700; color: var(--text1); }
.ach-title .app-ic { width: 16px; height: 16px; color: var(--brand-1); }
.ach-count { font-size: 12px; color: var(--text2); white-space: nowrap; }
.ach-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 10px; }
.ach-item { display: flex; flex-direction: column; align-items: center; gap: 3px; padding: 12px 4px 10px; border: 1px solid var(--border); border-radius: 14px; background: var(--bg-soft, #fff); cursor: pointer; color: var(--text1); font-family: inherit; }
.ach-ic { width: 40px; height: 40px; border-radius: 50%; display: flex; align-items: center; justify-content: center; background: color-mix(in srgb, var(--brand-1) 12%, transparent); color: var(--brand-1); }
.ach-ic .app-ic { width: 20px; height: 20px; }
.ach-item.locked { opacity: .55; }
.ach-item.locked .ach-ic { background: color-mix(in srgb, var(--border) 55%, transparent); color: var(--text2); }
.ach-item.tier-1 .ach-ic { color: #b0703c; }
.ach-item.tier-2 .ach-ic { color: #8b9096; }
.ach-item.tier-3 .ach-ic { color: #c09a3e; }
.ach-name { font-size: 13px; font-weight: 700; white-space: nowrap; }
.ach-tier { font-size: 11px; color: var(--text2); white-space: nowrap; }
.ach-prog { font-size: 11px; color: var(--text2); white-space: nowrap; font-variant-numeric: tabular-nums; }
.ach-detail { margin-top: 10px; border-top: 1px dashed var(--border); padding-top: 10px; }
.ach-detail-title { font-size: 13px; font-weight: 700; color: var(--text1); margin-bottom: 8px; }
.ach-tier-row { display: flex; align-items: center; gap: 10px; font-size: 12.5px; color: var(--text1); padding: 4px 0; }
.ach-tier-dot { width: 22px; height: 22px; border-radius: 50%; display: inline-flex; align-items: center; justify-content: center; font-size: 11px; background: color-mix(in srgb, var(--border) 55%, transparent); color: var(--text2); flex: 0 0 auto; }
.ach-tier-dot.got { background: color-mix(in srgb, var(--brand-1) 16%, transparent); color: var(--brand-1); font-weight: 700; }
.ach-tier-state { margin-left: auto; font-size: 11.5px; color: var(--text2); white-space: nowrap; }
.ach-detail-next { margin-top: 6px; font-size: 12px; color: var(--text2); }
@media (max-width: 480px) { .ach-grid { gap: 8px; } .ach-ic { width: 36px; height: 36px; } }
/* 手机端不做卡片：成就与阅读足迹直接铺在暖纸底上——扁平排布，无底色/边框/圆角；
   桌面 1440px 保持原样；文件夹书格是书的设计，不动 */
@media (max-width: 767px) {
  .ach-card { background: transparent; border: none; border-radius: 0; box-shadow: none; padding: 0; margin-bottom: 0; }
  .ach-item { background: transparent; border: none; border-radius: 0; box-shadow: none; padding: 10px 2px 8px; }
  .ach-ic, .ach-item.locked .ach-ic { width: auto; height: auto; background: transparent; }
  .ach-ic .app-ic { width: 24px; height: 24px; }
  /* 阅读足迹与头区汉堡的覆写在 .heat-card 基样式之后（文件后半段），见该处 */
}
.bio { color: var(--text2); font-size: 14px; margin: 4px 0; }
.interests { color: var(--text2); font-size: 13px; margin: 4px 0; display: flex; align-items: center; gap: 5px; }
.interests .app-ic { width: 14px; height: 14px; }
.my-id {
  display: inline-flex; align-items: center; gap: 5px; font-size: 12.5px; color: var(--text2);
  background: var(--btn-bg); border: 1px solid var(--border);
  padding: 2px 12px; border-radius: 999px; cursor: pointer; margin: 0 0 8px;
}
.my-id .app-ic { width: 12px; height: 12px; }
.my-id:hover { color: var(--brand-1); border-color: color-mix(in srgb, var(--brand-1) 45%, transparent); }

.cover-edit {
  padding: 6px 14px; border-radius: 999px;
  background: color-mix(in srgb, var(--bg) 55%, transparent); color: var(--text1); font-size: 12px; cursor: pointer;
  display: inline-flex; align-items: center; gap: 4px;
  border: 1px solid var(--border);
}
.cover-edit:hover { border-color: color-mix(in srgb, var(--brand-1) 50%, transparent); color: var(--brand-1); }
.cover-edit .app-ic { width: 13px; height: 13px; }
.cover-edit:hover { background: rgba(0,0,0,.5); }
.bg-modal { max-width: 460px; }
.bg-section { margin-bottom: 16px; }
.bg-sec-title { font-size: 12.5px; color: var(--text2); margin-bottom: 8px; }
.cover-grid { display: grid; grid-template-columns: repeat(5, 1fr); gap: 8px; }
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
  font-size: 24px; color: var(--text2); background: var(--btn-bg);
}
.cover-thumb-name { position: absolute; left: 6px; bottom: 5px; z-index: 1; font-size: 10.5px; color: #fff; text-shadow: 0 1px 2px rgba(0,0,0,.55); }
.upload-bg { display: inline-flex; align-items: center; }

.center.small { font-size: 12.5px; padding: 12px 0; }

.tabs-row { display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap; }
/* pill 跳动修复：按钮行单行不换行（横向可滑），选中只变底色/文字色，尺寸与未选中完全一致
   （旧 bug：flex-wrap 换行 + 选中 font-weight 600 变宽，换行点跟着变，"动态"会跳一下） */
.tabs-btns { display: flex; gap: 8px; flex-wrap: nowrap; overflow-x: auto; scrollbar-width: none; flex: 0 1 auto; min-width: 0; }
.tabs-btns::-webkit-scrollbar { display: none; }
.tabs-side { flex: 1; display: flex; align-items: center; gap: 8px; min-width: 0; }
.tabs-search {
  flex: 1; min-width: 0;
  padding: 7px 12px; border-radius: 10px; border: 1px solid var(--border);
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
  padding: 6px 12px;
  font-size: 12px;
  font-weight: 700;
  color: var(--text2);
  cursor: pointer;
  white-space: nowrap;
}
.view-toggle button.on { background: var(--brand-1); color: #fff; }
.new-note { white-space: nowrap; }
.tab {
  flex: 0 0 auto; padding: 8px 18px; border: none; border-radius: 999px;
  background: transparent; color: var(--text2); font-size: 13.5px; font-weight: 600; cursor: pointer;
  transition: background .2s, color .2s; white-space: nowrap;
}
.tab.on { background: var(--card-bg); color: var(--brand-1); box-shadow: var(--shadow-1); }

.feed-list { display: flex; flex-direction: column; gap: 6px; }
.feed-item {
  display: flex; align-items: center; gap: 12px;
  padding: 12px 16px; border-radius: 12px;
  background: var(--bg-soft); border: 1px solid var(--border);
  cursor: pointer; transition: all .2s;
}
.feed-item:hover { transform: translateX(4px); border-color: color-mix(in srgb, var(--brand-1) 40%, transparent); }
.feed-ic { font-size: 16px; display: inline-flex; color: var(--brand-1); }
.feed-ic .app-ic { width: 15px; height: 15px; }
.feed-txt { flex: 1; font-size: 13.5px; color: var(--text1); overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.feed-time { font-size: 12px; color: var(--text2); flex-shrink: 0; }
.note-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(240px, 1fr)); gap: 14px; }
/* 封面文件夹格子：每格一张大封面 + 夹名 + 篇数，点开进书房对应文件夹 */
.folder-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(120px, 1fr));
  gap: 16px 12px;
}
.folder-tile { cursor: pointer; text-align: center; }
.folder-tile .book-cover { margin: 0 auto; box-shadow: 0 4px 14px rgba(0, 0, 0, .16); }
.folder-tile:active .book-cover { transform: scale(.97); }
.folder-name { margin: 8px 0 0; font-size: 13.5px; font-weight: 700; color: var(--text1); overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.folder-count { margin: 2px 0 0; font-size: 11.5px; color: var(--text2); }
/* 信息行：封面缩略图 + 标题 + 摘要 + 日期 + 计数（比原来只有标题多得多） */
.note-list { display: flex; flex-direction: column; gap: 10px; }
.note-row {
  display: flex; gap: 12px; align-items: flex-start;
  background: var(--card-bg); border: 1px solid var(--border);
  border-radius: 14px; padding: 12px 14px; cursor: pointer;
}
.note-row:active { transform: scale(.99); }
.note-row-body { flex: 1; min-width: 0; }
.note-row-top { display: flex; align-items: center; gap: 8px; margin-bottom: 4px; }
.note-row-date { margin-left: auto; font-size: 11px; color: var(--text2); flex-shrink: 0; }
.note-row-title { font-family: var(--font-display); font-size: 15.5px; font-weight: 700; margin: 0 0 3px; color: var(--text1); line-height: 1.45; overflow: hidden; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; }
.note-row-excerpt { margin: 0 0 6px; font-size: 12.5px; color: var(--text2); line-height: 1.55; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.note-card {
  background: var(--card-bg); border: 1px solid var(--border);
  border-radius: 16px; padding: 18px 20px; cursor: pointer;
  transition: transform .25s, border-color .25s;
}
.note-card:hover { transform: translateY(-3px); border-color: color-mix(in srgb, var(--brand-1) 40%, transparent); }
.card-top { display: flex; justify-content: space-between; margin-bottom: 8px; }
.type-badge {
  font-size: 11px; padding: 2px 9px; border-radius: 999px;
  color: var(--brand-1); background: color-mix(in srgb, var(--brand-1) 12%, transparent);
}
.vis { font-size: 11px; color: var(--text2); }
.card-title { font-size: 15px; font-weight: 700; margin: 0 0 10px; color: var(--text1); line-height: 1.4; }
.card-stats { display: flex; gap: 12px; font-size: 12px; color: var(--text2); }
.card-stats span { display: inline-flex; align-items: center; gap: 3px; }
.card-stats .app-ic { width: 13px; height: 13px; }
.empty { color: var(--text2); }

.modal-mask {
  position: fixed; inset: 0; z-index: 200;
  background: var(--overlay-bg);
  display: flex; align-items: center; justify-content: center;
  padding: 16px;
  box-sizing: border-box;
}
.modal {
  margin: 0 auto;
  width: 400px; max-width: 92vw;
  background: var(--bg-soft); border: 1px solid var(--border);
  border-radius: 18px; padding: 26px;
}
/* 移动端：编辑资料等弹窗收小 */
@media (max-width: 640px) {
  .modal {
    max-width: 86vw;
    padding: 18px 16px;
    border-radius: 14px;
  }
}
.modal h3 { margin: 0 0 16px; color: var(--text1); }
.modal-actions { display: flex; justify-content: flex-end; gap: 10px; margin-top: 8px; }
.cancel { padding: 8px 18px; border-radius: 999px; border: 1px solid var(--border); background: transparent; color: var(--text2); cursor: pointer; }
.save { padding: 8px 20px; border: none; border-radius: 999px; background: linear-gradient(135deg, var(--brand-1), var(--brand-2)); color: #fff; cursor: pointer; font-weight: 600; }

/* ══ 全幅头：背景铺满到内容区边缘（桌面顶到壳顶，手机左右出血、留在手机顶栏之下），不再是浮着的白卡 ══ */
.profile-hero {
  position: relative;
  margin: -92px -24px 0;
  padding: 104px 28px 24px;
  background:
    radial-gradient(120% 90% at 85% 0%, color-mix(in srgb, var(--brand-2) 22%, transparent), transparent 55%),
    linear-gradient(150deg, color-mix(in srgb, var(--brand-1) 16%, transparent), color-mix(in srgb, var(--brand-2) 10%, transparent) 55%, transparent);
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
.profile-hero > * { position: relative; z-index: 1; }
.profile-hero .hero-main { max-width: 1004px; margin: 0 auto; }
.profile-hero .hero-top { max-width: 1004px; margin: 0 auto 6px; display: flex; align-items: center; }
.hero-top-spacer { flex: 1; }
.hero-burger {
  width: 44px; height: 44px; border-radius: 12px; cursor: pointer;
  border: 1px solid var(--border); background: color-mix(in srgb, var(--bg) 60%, transparent);
  color: var(--text1); display: inline-flex; align-items: center; justify-content: center;
}
.hero-burger .app-ic { width: 22px; height: 22px; }
.hero-burger:hover { border-color: color-mix(in srgb, var(--brand-1) 50%, transparent); color: var(--brand-1); }
.hero-stats { display: flex; gap: 26px; margin: 16px 0 0; flex-wrap: wrap; }
.hstat {
  display: flex; flex-direction: row; align-items: baseline; gap: 5px;
  background: none; border: none; padding: 2px 0; cursor: pointer; font-family: inherit; white-space: nowrap;
}
button.hstat:hover b { color: var(--brand-1); }
.hstat b { font-size: 17px; color: var(--text1); font-variant-numeric: tabular-nums; }
.hstat span { font-size: 12px; color: var(--text2); }
span.hstat { cursor: default; }
.hero-sub { display: flex; flex-wrap: wrap; gap: 6px 18px; margin: 10px 0 0; font-size: 12.5px; color: var(--text2); }
.hero-sub span + span::before { content: '·'; margin-right: 18px; color: var(--text2); }
.hero-actions { display: flex; gap: 10px; margin-top: 16px; }
/* 自己主页单列（右侧栏已拿掉关注/粉丝卡片，不再占 280px） */
.profile-wrap.is-me { grid-template-columns: minmax(0, 1fr); }
@media (max-width: 640px) {
  .profile-hero { margin: 0 -14px 0; padding: 16px 16px 20px; }
  .profile-hero .hero-main, .profile-hero .hero-top { max-width: none; }
  .hero-stats { gap: 20px; }
}

/* ══ 阅读足迹（热力图重做）：按周排的月历格子 + 铜色深浅 + 月份标签 + 图例 ══ */
.heat-card { position: relative; background: var(--card-bg); border: 1px solid var(--border); border-radius: 18px; padding: 16px 18px; }
/* 手机端不做卡片（续）：阅读足迹同成就一样铺平；汉堡已进顶栏，头区原位置手机端隐藏。
   注意：这两条基样式在文件后半段，覆写必须放在它们之后（与成就那段分开放），否则会被基样式盖掉 */
@media (max-width: 767px) {
  .heat-card { background: transparent; border: none; border-radius: 0; box-shadow: none; padding: 0; }
  .hero-burger { display: none; }
}
.heat-head { display: flex; justify-content: space-between; align-items: center; gap: 10px; flex-wrap: wrap; }
.heat-title { display: inline-flex; align-items: center; gap: 6px; font-size: 14px; font-weight: 700; color: var(--text1); }
.heat-title .app-ic { width: 16px; height: 16px; color: var(--brand-1); }
.heat-side { display: inline-flex; align-items: center; gap: 12px; }
.heat-streak { display: inline-flex; align-items: center; gap: 4px; font-size: 12px; font-weight: 700; color: var(--brand-1); }
.heat-streak .app-ic { width: 14px; height: 14px; }
.heat-more { border: none; background: none; color: var(--text2); font-size: 12px; cursor: pointer; padding: 0; }
.heat-more:hover { color: var(--brand-1); }
.heat-meta { margin: 8px 0 12px; font-size: 12px; color: var(--text2); }
.heat-empty { font-size: 12.5px; color: var(--text2); padding: 6px 0 10px; }
.heat-grid-wrap { overflow-x: auto; scrollbar-width: none; padding-bottom: 2px; }
.heat-grid-wrap::-webkit-scrollbar { display: none; }
.heat-labels, .heat-grid { display: flex; gap: 3px; }
.heat-labels { margin-bottom: 4px; }
.heat-label { flex: 0 0 auto; width: 14px; font-size: 10px; color: var(--text2); white-space: nowrap; overflow: visible; }
.heat-col { flex: 0 0 auto; width: 14px; display: flex; flex-direction: column; gap: 3px; }
.heat-dot { width: 14px; height: 14px; border-radius: 4px; background: color-mix(in srgb, var(--border) 60%, transparent); }
/* 悬停提示：深棕气泡，划过格子立刻出现（代替系统 title） */
.heat-tip {
  position: absolute;
  transform: translate(-50%, -100%);
  background: rgba(43, 33, 24, .94);
  color: #f5efe2;
  font-size: 12px;
  line-height: 1;
  white-space: nowrap;
  padding: 7px 10px;
  border-radius: 8px;
  pointer-events: none;
  box-shadow: 0 6px 18px rgba(0, 0, 0, .25);
  z-index: 5;
}
.heat-dot.blank { background: transparent; }
.heat-dot.lv1 { background: color-mix(in srgb, var(--brand-1) 28%, transparent); }
.heat-dot.lv2 { background: color-mix(in srgb, var(--brand-1) 50%, transparent); }
.heat-dot.lv3 { background: color-mix(in srgb, var(--brand-1) 72%, transparent); }
.heat-dot.lv4 { background: var(--brand-1); }
.heat-legend { display: flex; align-items: center; justify-content: flex-end; gap: 4px; margin-top: 10px; font-size: 11px; color: var(--text2); }
.heat-legend .heat-dot { width: 12px; height: 12px; }

/* ══ 侧边抽屉：左侧滑出，遮罩盖住内容页；设置放最底部 ══ */
.drawer-mask { position: fixed; inset: 0; z-index: 250; background: rgba(0, 0, 0, .38); }
.drawer {
  position: fixed; top: 0; left: 0; bottom: 0; z-index: 260;
  width: min(300px, 84vw);
  background: var(--bg-soft); border-right: 1px solid var(--border);
  box-shadow: 8px 0 32px rgba(0, 0, 0, .18);
  display: flex; flex-direction: column;
  padding: calc(env(safe-area-inset-top, 0px) + 14px) 0 calc(env(safe-area-inset-bottom, 0px) + 14px);
  box-sizing: border-box;
  transform: translateX(-105%); visibility: hidden;
  transition: transform .28s ease, visibility 0s .28s;
}
.drawer.open { transform: none; visibility: visible; transition: transform .28s ease; }
.drawer-head { display: flex; align-items: center; gap: 12px; padding: 6px 18px 14px; border-bottom: 1px solid var(--border); }
.drawer-avatar {
  width: 48px; height: 48px; border-radius: 50%; flex-shrink: 0;
  background: linear-gradient(135deg, var(--brand-1), var(--brand-2));
  color: #fff; font-size: 19px;
  display: flex; align-items: center; justify-content: center; overflow: hidden;
}
.drawer-avatar img { width: 100%; height: 100%; object-fit: cover; }
.drawer-id { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 3px; }
.drawer-id b { font-size: 15px; color: var(--text1); overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.drawer-id span { font-size: 12px; color: var(--text2); overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.drawer-close { border: none; background: none; color: var(--text2); cursor: pointer; padding: 6px; flex-shrink: 0; }
.drawer-close .app-ic { width: 18px; height: 18px; }
.drawer-close:hover { color: var(--brand-1); }
.drawer-nav { flex: 1; overflow-y: auto; padding: 8px 10px; display: flex; flex-direction: column; }
.drawer-nav button, .drawer-foot button {
  display: flex; align-items: center; gap: 12px; width: 100%;
  padding: 13px 10px; background: none; border: none; border-bottom: 1px solid var(--border);
  cursor: pointer; font-size: 14px; color: var(--text1); text-align: left; font-family: inherit;
}
.drawer-nav button:last-child { border-bottom: none; }
.drawer-nav button .app-ic, .drawer-foot button .app-ic { width: 18px; height: 18px; color: var(--text2); flex-shrink: 0; }
.drawer-nav button span, .drawer-foot button span { flex: 1; min-width: 0; }
.drawer-nav button i, .drawer-foot button i { font-style: normal; color: var(--text2); font-size: 16px; flex-shrink: 0; }
.drawer-nav button:hover span, .drawer-foot button:hover span { color: var(--brand-1); }
.drawer-foot { border-top: 1px solid var(--border); padding: 8px 10px 0; }
.drawer-foot button { border-bottom: none; }
@media (hover: none) and (pointer: coarse) {
  .hero-burger, .drawer-close { min-width: 44px; min-height: 44px; }
  .drawer-nav button, .drawer-foot button { min-height: 48px; }
}
</style>