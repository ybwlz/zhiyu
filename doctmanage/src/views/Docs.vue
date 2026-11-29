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
import { useRoute, useRouter } from 'vue-router'
import api from '@/utils/api.js'
import { useAuthStore } from '@/stores/auth.js'
import { ElMessage } from 'element-plus'
import AppIcon from '@/design/AppIcon.vue'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

// /zhiyu/docs/:key 不再就地渲染正文：直接转全屏阅读器（旧链接继续可用）
const redirectToReader = (key) => {
  if (key) router.replace('/zhiyu/notes/' + key)
}
if (route.params.key) redirectToReader(route.params.key)
watch(() => route.params.key, (key) => { if (key) redirectToReader(key) })

// ── 阅览室数据：GET /api/reading-list（按加入时间倒序，第一项 = 最近在读） ──
const roomList = ref([])
const roomLoading = ref(false)
const loadRoom = async () => {
  if (!auth.isLogin) { roomList.value = []; return }
  roomLoading.value = true
  try {
    const res = await api.get('/reading-list', { params: { t: Date.now() } })
    roomList.value = Array.isArray(res.data) ? res.data : []
  } catch (e) { roomList.value = [] }
  roomLoading.value = false
}
watch(() => auth.isLogin, (v) => { if (v) loadRoom() }, { immediate: true })
onMounted(loadRoom)

// ── 本地阅读进度：阅读器滚动时写入 zhiyu_progress_<docId> ──
//    { pct: 0-100, heading: 当前小节标题, ts: 保存时间 }；没有记录 = 还没读过。
const FINISHED_PCT = 98
const progressOf = (doc) => {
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
  if (searchText.value && !(d.title || '').includes(searchText.value)) return false
  if (filterType.value && (d.type || '未分类') !== filterType.value) return false
  return true
}
const waitingList = computed(() => readingList.value.slice(1).filter(matchFilter))
const finishedFiltered = computed(() => finishedList.value.filter(matchFilter))
const currentVisible = computed(() => {
  const c = currentRead.value
  return c && matchFilter(c) ? c : null
})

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
  if (sameDay(d, now)) return `今天 ${hm}`
  if (sameDay(d, yest)) return `昨天 ${hm}`
  return `${d.getMonth() + 1}月${d.getDate()}日`
}
const fmtRelative = (ts) => {
  if (!ts) return ''
  const diff = Date.now() - ts
  if (diff < 0) return '刚刚'
  const m = Math.floor(diff / 60000)
  if (m < 1) return '刚刚'
  if (m < 60) return `${m}分钟前`
  const h = Math.floor(m / 60)
  if (h < 24) return `${h}小时前`
  const d = Math.floor(h / 24)
  if (d < 30) return `${d}天前`
  return fmtDateTime(ts)
}
// 「已读至 第三章 PID控制基础 · 32分钟前」——heading 与时间都来自真实记录
const progressText = (doc) => {
  const p = progressOf(doc)
  if (p && p.pct > 0) {
    const where = p.heading ? `已读至 ${p.heading}` : '已读到这里'
    return `${where} · ${fmtRelative(p.ts)}`
  }
  return `上次读到这里 · ${fmtDateTime(doc.updated_at || doc.created_at)}`
}
const progressPct = (doc) => Math.round(progressOf(doc)?.pct ?? 0)

// ── 打开 / 移出 / 加入 ──
const openDoc = (doc) => {
  const key = doc.public_id || doc.id
  if (key) router.push('/zhiyu/notes/' + key)
}
const removeFromRoom = async (doc) => {
  try { await api.delete('/reading-list/' + doc.id) } catch (e) { /* 忽略 */ }
  roomList.value = roomList.value.filter(d => d.id !== doc.id)
  ElMessage.success('已移出阅览室')
}
const addToRoom = async (doc) => {
  try {
    await api.post('/reading-list', { doc_id: doc.id, source: 'study' })
    await loadRoom()
    ElMessage.success('已加入阅览室')
  } catch (e) { ElMessage.error(e.response?.data?.error || '加入失败') }
}
const isInRoom = (doc) => roomList.value.some(d => d.id === doc.id)

// 添加笔记弹窗：只列自己的书房笔记（GET /api/docs?scope=mine，不掺广场笔记）
const addOpen = ref(false)
const addQuery = ref('')
const myNotes = ref([])
const addLoading = ref(false)
const openAdd = async () => {
  addOpen.value = true
  addQuery.value = ''
  if (!myNotes.value.length) {
    addLoading.value = true
    try {
      const res = await api.get('/docs', { params: { scope: 'mine' } })
      myNotes.value = Array.isArray(res.data) ? res.data : []
    } catch (e) { myNotes.value = [] }
    addLoading.value = false
  }
}
const addList = computed(() => {
  const q = addQuery.value.trim()
  return myNotes.value.filter(d => !q || (d.title || '').includes(q))
})

// 全局 AI 助手「打开笔记」→ 在阅览室就地打开（去全屏阅读器）；不在阅览室才跳广场
const onAiOpenNote = (e) => {
  const id = e.detail?.id
  const pubId = e.detail?.public_id
  if (!id && !pubId) return
  const doc = roomList.value.find(d => d.id === id) || (pubId ? roomList.value.find(d => d.public_id === pubId) : null)
  if (doc) {
    openDoc(doc)
    ElMessage.success('已打开《' + (doc.title || '') + '》')
  } else {
    router.push('/zhiyu/notes/' + (pubId || id))
  }
}
onMounted(() => { window.addEventListener('zhiyu:ai-open-note', onAiOpenNote) })
onUnmounted(() => { window.removeEventListener('zhiyu:ai-open-note', onAiOpenNote) })
</script>

<template>
  <div class="room">
    <header class="room-head">
      <div>
        <h1 class="room-title">阅览室</h1>
        <p class="room-sub">正在读的，和等着读的，都在桌上</p>
      </div>
      <div class="room-head-right">
        <label class="room-search">
          <AppIcon name="search" />
          <input v-model="searchText" type="search" placeholder="在桌上找书…" />
        </label>
        <button v-if="auth.isLogin" class="room-add" type="button" @click="openAdd">＋ 添加</button>
      </div>
    </header>

    <div v-if="!auth.isLogin" class="room-empty">
      <AppIcon name="lock" />
      <p>请先登录后使用阅览室</p>
      <button class="room-cta" type="button" @click="router.push('/login')">去登录</button>
    </div>
    <div v-else-if="roomLoading" class="room-empty">
      <p>正在把桌上的书摆好…</p>
    </div>
    <div v-else-if="!roomList.length" class="room-empty">
      <AppIcon name="book-open" />
      <p>阅览室的桌上还是空的</p>
      <p class="room-empty-sub">去笔记广场或书房，把想读的笔记加入阅览室</p>
      <div class="room-empty-acts">
        <button class="room-cta" type="button" @click="router.push('/zhiyu/notes')">去广场逛逛</button>
        <button class="room-cta ghost" type="button" @click="router.push('/zhiyu/admin')">去书房</button>
      </div>
    </div>

    <template v-else>
      <!-- 正在读：桌上最大的一本 -->
      <section v-if="currentVisible" class="room-sec">
        <h2 class="room-h">正在读</h2>
        <div class="now-card" @click="openDoc(currentVisible)">
          <span class="now-ic"><AppIcon name="book-open" /></span>
          <div class="now-body">
            <p class="now-title">{{ currentVisible.title }}</p>
            <p class="now-meta">{{ currentVisible.author_nickname || currentVisible.author_username || '系统' }} · {{ currentVisible.type || '笔记' }}</p>
            <div class="now-bar"><div class="now-fill" :style="{ width: progressPct(currentVisible) + '%' }"></div></div>
            <p class="now-prog">{{ progressText(currentVisible) }}<span v-if="progressPct(currentVisible) > 0"> · 已读 {{ progressPct(currentVisible) }}%</span></p>
          </div>
          <span class="now-go">继续阅读 →</span>
          <button class="now-out" type="button" title="移出阅览室" @click.stop="removeFromRoom(currentVisible)">移出</button>
        </div>
      </section>
      <p v-else-if="currentRead && !currentVisible" class="room-empty-sub">没有匹配「{{ searchText || filterType }}」的书</p>

      <!-- 桌上的书：等读 -->
      <section v-if="waitingList.length" class="room-sec">
        <h2 class="room-h">桌上的书 <span class="room-h-count">{{ waitingList.length }} 本等读</span></h2>
        <div class="desk-list">
          <div v-for="d in waitingList" :key="d.id" class="desk-row" @click="openDoc(d)">
            <span class="desk-ic"><AppIcon name="doc" /></span>
            <div class="desk-body">
              <p class="desk-title">{{ d.title }}</p>
              <p class="desk-meta">{{ d.author_nickname || d.author_username || '系统' }} · {{ d.type || '笔记' }}<span v-if="progressPct(d) > 0"> · 已读 {{ progressPct(d) }}%</span></p>
              <div v-if="progressPct(d) > 0" class="desk-bar"><div class="desk-fill" :style="{ width: progressPct(d) + '%' }"></div></div>
            </div>
            <span v-if="d.origin_id" class="desk-tag">来自广场</span>
            <button class="desk-out" type="button" title="移出阅览室" @click.stop="removeFromRoom(d)"><AppIcon name="x" /></button>
          </div>
        </div>
      </section>

      <!-- 读完：本地进度 ≥98% 的书（后端没有「已读完」状态，见文件头注释） -->
      <section class="room-sec">
        <h2 class="room-h">读完</h2>
        <div v-if="finishedFiltered.length" class="desk-list">
          <div v-for="d in finishedFiltered" :key="d.id" class="desk-row done" @click="openDoc(d)">
            <span class="desk-ic done-ic"><AppIcon name="check" /></span>
            <div class="desk-body">
              <p class="desk-title">{{ d.title }}</p>
              <p class="desk-meta">{{ d.author_nickname || d.author_username || '系统' }} · {{ d.type || '笔记' }} · 已读完</p>
            </div>
            <button class="desk-out" type="button" title="移出阅览室" @click.stop="removeFromRoom(d)"><AppIcon name="x" /></button>
          </div>
        </div>
        <p v-else class="room-quiet">还没有读完的书——一本书读到末尾，就会自动留在这里。</p>
      </section>
    </template>

    <!-- 添加笔记弹窗 -->
    <div v-if="addOpen" class="add-mask" @click.self="addOpen = false">
      <div class="add-panel">
        <h3>＋ 添加到阅览室</h3>
        <p class="add-tip">从我的书房中挑选笔记，加入本次学习的工作台。想用广场笔记？先在广场点「加入书房」。</p>
        <input v-model="addQuery" class="add-search" placeholder="搜索标题…" />
        <div v-if="addLoading" class="add-empty">加载中…</div>
        <div v-else-if="!addList.length" class="add-empty">没有匹配的笔记</div>
        <div v-else class="add-list">
          <div v-for="d in addList" :key="d.id" class="add-item">
            <span class="add-title">{{ d.title }}</span>
            <span class="add-meta">{{ d.type }}</span>
            <button
              class="add-btn"
              :class="{ in: isInRoom(d) }"
              @click="isInRoom(d) ? removeFromRoom(d) : addToRoom(d)"
            >{{ isInRoom(d) ? '✓ 已加入' : '加入' }}</button>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.room {
  max-width: 880px;
  margin: 0 auto;
  padding: 48px 40px 64px;
}
.room-head {
  display: flex; align-items: flex-end; justify-content: space-between; gap: 24px;
  margin-bottom: 30px; padding-bottom: 26px;
  border-bottom: 1px solid var(--hairline, var(--border));
}
.room-title {
  margin: 0 0 8px; font-size: 40px; font-weight: 700; line-height: 1.15; letter-spacing: .02em;
  color: var(--text1);
  font-family: var(--font-display);
}
.room-sub { margin: 0; font-size: 14px; color: var(--text2); }
.room-head-right { display: flex; align-items: center; gap: 12px; padding-bottom: 6px; flex-shrink: 0; }
.room-search {
  display: flex; align-items: center; gap: 8px;
  width: 220px; padding: 9px 16px;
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
  color: var(--brand-1); font-size: 14px; font-weight: 600; white-space: nowrap;
}
.room-add:hover { background: color-mix(in srgb, var(--brand-1) 18%, transparent); }

.room-sec { margin-bottom: 32px; }
.room-sec + .room-sec { border-top: 1px solid var(--hairline, var(--border)); padding-top: 30px; }
/* 区块标题：kicker 式——小号衬线、宽字距、铜棕，后面一条细线拉满（与简报同款） */
.room-h {
  margin: 0 0 16px; font-size: 12.5px; font-weight: 700; letter-spacing: .28em; color: var(--brand-1);
  font-family: var(--font-display);
  display: flex; align-items: center; gap: 12px;
}
.room-h::after { content: ''; flex: 1; height: 1px; background: var(--hairline, var(--border)); }
.room-h-count { letter-spacing: .08em; color: var(--text2); font-weight: 400; }

/* 正在读：上下细线夹住，无底色、无阴影、无圆角（不是卡片墙） */
.now-card {
  display: flex; align-items: center; gap: 18px;
  border-top: 1px solid var(--hairline, var(--border));
  border-bottom: 1px solid var(--hairline, var(--border));
  padding: 22px 2px; cursor: pointer; position: relative;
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
  margin: 0 0 6px; font-size: 19px; font-weight: 700; color: var(--text1);
  font-family: var(--font-display);
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.now-card:hover .now-title { color: var(--brand-1); }
.now-meta { margin: 0 0 12px; font-size: 13.5px; color: var(--text2); }
.now-bar { height: 2px; background: var(--hairline, var(--border)); border-radius: 2px; overflow: hidden; }
.now-fill { height: 100%; background: var(--brand-1); transition: width .3s ease; }
.now-prog { margin: 10px 0 0; font-size: 13px; color: var(--text2); }
.now-go { flex-shrink: 0; font-size: 14.5px; font-weight: 600; color: var(--brand-1); white-space: nowrap; }
.now-out {
  position: absolute; right: 2px; top: -11px;
  border: 1px solid var(--border); border-radius: 999px;
  background: var(--bg); color: var(--text2);
  font-size: 11.5px; padding: 2px 10px; cursor: pointer;
}
.now-out:hover { color: var(--brand-1); border-color: var(--brand-1); }

/* 桌上的书：行与行之间只用细线 */
.desk-list { border-top: 1px solid var(--hairline, var(--border)); }
.desk-row {
  display: flex; align-items: center; gap: 12px;
  padding: 14px 0; border-bottom: 1px solid var(--hairline, var(--border));
  cursor: pointer; position: relative;
}
.desk-ic { color: var(--text2); display: inline-flex; flex-shrink: 0; }
.desk-ic .app-ic { width: 17px; height: 17px; }
.desk-ic.done-ic { color: var(--brand-1); }
.desk-body { flex: 1; min-width: 0; }
.desk-title {
  margin: 0 0 4px; font-size: 15.5px; color: var(--text1);
  font-family: var(--font-display);
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.desk-row:hover .desk-title { color: var(--brand-1); }
.desk-row.done .desk-title { color: var(--text2); }
.desk-meta { margin: 0; font-size: 12.5px; color: var(--text2); }
.desk-bar { height: 2px; background: var(--hairline, var(--border)); border-radius: 2px; overflow: hidden; margin-top: 8px; max-width: 220px; }
.desk-fill { height: 100%; background: var(--brand-1); }
.desk-tag { flex-shrink: 0; font-size: 11.5px; color: var(--text2); border: 1px solid var(--border); border-radius: 999px; padding: 2px 9px; }
.desk-out {
  flex-shrink: 0; width: 26px; height: 26px; border-radius: 50%;
  border: none; background: transparent; color: var(--text2);
  display: inline-flex; align-items: center; justify-content: center; cursor: pointer;
  opacity: 0; transition: opacity .15s;
}
.desk-out .app-ic { width: 14px; height: 14px; }
.desk-row:hover .desk-out { opacity: 1; }
.desk-out:hover { color: var(--brand-1); background: color-mix(in srgb, var(--brand-1) 10%, transparent); }

.room-quiet { margin: 0; font-size: 13.5px; color: var(--text2); padding: 8px 0; }
.room-empty { text-align: center; padding: 72px 16px; color: var(--text2); }
.room-empty .app-ic { width: 40px; height: 40px; color: var(--brand-1); margin-bottom: 12px; }
.room-empty p { margin: 0 0 8px; font-size: 15px; color: var(--text1); font-family: var(--font-display); }
.room-empty-sub { margin: 0; font-size: 13.5px; color: var(--text2); }
.room-empty-acts { display: flex; gap: 12px; justify-content: center; margin-top: 20px; }
.room-cta {
  padding: 10px 24px; border-radius: 999px; cursor: pointer;
  border: none; background: var(--tan-btn, #c08a4e); color: #fff;
  font-size: 14px; font-weight: 600;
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
  background: var(--bg-soft); border: 1px solid var(--border); border-radius: 16px;
  padding: 22px 24px; box-shadow: var(--shadow-1);
  display: flex; flex-direction: column; box-sizing: border-box;
}
.add-panel h3 { margin: 0 0 8px; font-size: 16px; font-weight: 700; color: var(--text1); font-family: var(--font-display); }
.add-tip { margin: 0 0 14px; font-size: 13px; line-height: 1.7; color: var(--text2); }
.add-search {
  width: 100%; box-sizing: border-box; padding: 10px 14px; margin-bottom: 12px;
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
.add-meta { font-size: 12px; color: var(--text2); flex-shrink: 0; }
.add-btn {
  flex-shrink: 0; padding: 6px 16px; border-radius: 999px; cursor: pointer;
  border: 1px solid color-mix(in srgb, var(--brand-1) 45%, transparent);
  background: transparent; color: var(--brand-1); font-size: 13px;
}
.add-btn.in { background: color-mix(in srgb, var(--brand-1) 12%, transparent); border-color: transparent; }

@media (max-width: 860px) {
  .room { padding: 68px 16px 80px; /* 68px：让开顶部 52px 固定栏 */ }
  .room-head { flex-direction: column; align-items: flex-start; gap: 16px; }
  .room-title { font-size: 30px; }
  .room-head-right { width: 100%; padding-bottom: 0; }
  .room-search { flex: 1; width: auto; }
  .now-card { flex-wrap: wrap; gap: 14px; }
  .now-body { flex: 1 1 calc(100% - 70px); }
  .now-go { margin-left: 70px; }
  .desk-out { opacity: 1; }
}
</style>
