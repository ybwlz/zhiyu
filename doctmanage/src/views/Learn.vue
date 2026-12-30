<!-- 今日简报：登录后的落点，也是点 logo 回到的「家」。
     按方案一（每日简报参考图）：大日期就是标题，没有「今日简报」四个字；
     右上是搜索、铃铛、头像；只讲四件事：今日一问、继续阅读、最近更新、今日待复习。 -->
<template>
  <div class="digest">
    <header class="dg-head">
      <div class="dg-head-left">
        <p class="dg-date">{{ dateText }}</p>
        <p class="dg-sub">{{ subText }}</p>
      </div>
      <div class="dg-head-right">
        <label class="dg-search">
          <AppIcon name="search" />
          <input
            v-model="searchText"
            type="search"
            :aria-label="$t('搜索我的笔记…')" :placeholder="$t('搜索我的笔记…')"
            @keyup.enter="doSearch"
          />
        </label>
        <button class="dg-ai" type="button" :aria-label="$t('知屿 AI')" @click="go('/zhiyu/ai')">AI</button>
        <button class="dg-bell" type="button" :aria-label="$t('动态')" :title="$t('动态')" @click="go('/zhiyu/activity')">
          <AppIcon name="bell" />
        </button>
        <button class="dg-avatar" type="button" :aria-label="$t('我的')" :title="$t('我的')" @click="go(mePath)">
          <img loading="lazy" decoding="async" v-if="auth.user?.avatar" :src="auth.user.avatar" alt="" />
          <template v-else>{{ avatarChar }}</template><span class="dg-dot" />
        </button>
      </div>
    </header>

    <!-- 加载中：骨架屏（和广场同款灰块占位），不是空着的“还没有一问” -->
    <div v-if="loading" class="dg-skel-wrap" aria-hidden="true">
      <div v-for="i in 3" :key="'dg-skel-' + i" class="dg-skel-sec">
        <span class="dg-skel dg-skel-h"></span>
        <span class="dg-skel dg-skel-card"></span>
      </div>
    </div>
    <div v-else-if="loadError" class="dg-load-error">
      <p>{{ $t('简报没加载出来，可能是网络问题') }}</p>
      <button type="button" class="dg-retry" @click="loadAll">{{ $t('重新加载') }}</button>
    </div>
    <template v-else>
    <section class="dg-sec">
      <h2 class="dg-h">{{ $t('继续阅读') }}</h2>
      <div v-if="lastRead" class="dg-card dg-read" tabindex="0" role="button" :aria-label="$t('继续阅读《{title}》', { title: lastRead.title })" @keydown.enter.prevent.self="openDoc(lastRead)" @keydown.space.prevent.self="openDoc(lastRead)" @click="openDoc(lastRead)">
        <span class="dg-read-ic"><AppIcon name="doc" /></span>
        <div class="dg-read-body">
          <p class="dg-row-title">{{ lastRead.title }}</p>
          <p class="dg-meta">{{ lastReadSub }}</p>
        </div>
        <span class="dg-link">{{ $t('继续阅读 →') }}</span>
      </div>
      <p v-else-if="notesKnown" class="dg-empty">{{ $t('暂无阅读记录，') }}<button class="dg-link dg-all" type="button" @click="go('/zhiyu/docs')">{{ $t('去阅览室逛逛 →') }}</button></p>
      <p v-else class="dg-empty">{{ $t('阅读记录没加载出来，') }}<button class="dg-link dg-all" type="button" @click="loadAll">{{ $t('重新加载') }}</button></p>
    </section>

    <section class="dg-sec">
      <h2 class="dg-h">{{ $t('最近更新') }}<button v-if="myNotes.length > 4" class="dg-link dg-all" type="button" @click="go('/zhiyu/admin')">{{ $t('查看全部 →') }}</button></h2>
      <div v-if="recentUpdates.length" class="dg-list">
        <div
          v-for="n in recentUpdates"
          :key="n.id"
          class="dg-row" tabindex="0" role="button" :aria-label="$t('打开《{title}》', { title: n.title })" @keydown.enter.prevent.self="openDoc(n)" @keydown.space.prevent.self="openDoc(n)"
          @click="openDoc(n)"
        >
          <span class="dr-ic"><AppIcon name="doc" /></span>
          <span class="dr-name ellipsis">{{ n.title }}</span>
          <span class="dg-meta">{{ fmtDateTime(n.updated_at) }}</span>
        </div>
      </div>
      <p v-else-if="notesKnown" class="dg-empty">{{ $t('还没有笔记，') }}<button class="dg-link dg-all" type="button" @click="go('/zhiyu/edit')">{{ $t('写下第一篇 →') }}</button></p>
      <p v-else class="dg-empty">{{ $t('笔记没加载出来，') }}<button class="dg-link dg-all" type="button" @click="loadAll">{{ $t('重新加载') }}</button></p>
    </section>

    <section class="dg-sec dg-tools-sec">
      <h2 class="dg-h">{{ $t('学习工具') }}</h2>
      <div class="dg-tools">
        <button type="button" class="dg-tool" @click="go('/zhiyu/review')"><AppIcon name="hourglass" /><span>{{ $t('复习计划') }}</span></button>
        <button type="button" class="dg-tool" @click="go('/zhiyu/questions')"><AppIcon name="target" /><span>{{ $t('题库') }}</span></button>
        <button type="button" class="dg-tool" @click="go('/zhiyu/questions?tab=wrong')"><AppIcon name="doc" /><span>{{ $t('错题本') }}</span></button>
        <button type="button" class="dg-tool" @click="go('/zhiyu/focus')"><AppIcon name="clock" /><span>{{ $t('专注') }}</span></button>
        <button type="button" class="dg-tool" @click="go('/zhiyu/flashcards')"><AppIcon name="square" /><span>{{ $t('闪卡') }}</span></button>
        <button type="button" class="dg-tool" @click="go('/zhiyu/plans')"><AppIcon name="calendar" /><span>{{ $t('学习计划') }}</span></button>
        <button type="button" class="dg-tool" @click="go('/zhiyu/mastery')"><AppIcon name="chart" /><span>{{ $t('掌握度') }}</span></button>
      </div>
    </section>

    <button v-if="statsKnown" class="dg-review-strip" type="button" @click="goReview">
      <span class="dg-review-left"><AppIcon name="hourglass" />{{ $t('今日待复习 {n} 篇', { n: stats.due }) }}</span>
      <span v-if="stats.streak > 0 || stats.done_today > 0" class="dg-review-mid">{{ $t('今日已读 {n} 篇 · 连续 {d} 天', { n: stats.done_today, d: stats.streak }) }}</span>
      <span class="dg-review-right">{{ stats.due > 0 ? $t('查看复习计划 →') : $t('去广场逛逛 →') }}</span>
    </button>
    <div v-else class="dg-review-strip dg-review-unknown">
      <span class="dg-review-left">{{ $t('今日待复习没加载出来') }}</span>
      <button type="button" class="dg-link dg-all" @click="loadAll">{{ $t('重新加载') }}</button>
    </div>
    </template>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { useRouter } from 'vue-router'
import api from '@/utils/api.js'
import { useAuthStore } from '@/stores/auth.js'
import AppIcon from '@/design/AppIcon.vue'
import { onNetRecovered } from '@/utils/netState.js'
import { t } from '@/i18n/index.js'

const router = useRouter()
const auth = useAuthStore()

const stats = ref({ due: 0, done_today: 0, streak: 0, reviewed_total: 0 })
const loading = ref(true)
const loadError = ref(false)
const readingList = ref([])
const myNotes = ref([])
const statsKnown = ref(false)
const notesKnown = ref(false)
const searchText = ref('')

const mePath = computed(() => {
  const key = auth.user?.public_id || auth.user?.id
  return key ? '/zhiyu/user/' + key : '/login'
})
const avatarChar = computed(() => {
  const name = auth.user?.nickname || auth.user?.username || t('我')
  return String(name).trim().charAt(0) || t('我')
})

const dateText = computed(() => {
  const d = new Date()
  const week = ['星期日', '星期一', '星期二', '星期三', '星期四', '星期五', '星期六'][d.getDay()]
  return t('{m}月{d}日 {w}', { m: d.getMonth() + 1, d: d.getDate(), w: t(week) })
})
// 副标题按数据生成（P0-10）：有学习数据时讲数据，没数据时讲星期，始终只是一句平静的话
const subText = computed(() => {
  const s = statsKnown.value ? stats.value : { streak: 0, done_today: 0, due: 0 }
  if (s.streak >= 3) return t('连续学习 {n} 天，今天继续', { n: s.streak })
  if (s.done_today > 0) return t('今天已读 {n} 篇，继续保持', { n: s.done_today })
  if (s.due > 0) return t('今天还有 {n} 篇待复习', { n: s.due })
  const week = ['星期日', '星期一', '星期二', '星期三', '星期四', '星期五', '星期六'][new Date().getDay()]
  return t('{w}，适合记录与思考', { w: t(week) })
})
// 没有阅读记录时，先读总索引（学习路线图），再退到最近一篇自己的笔记
const lastRead = computed(() => {
  if (readingList.value[0]) return readingList.value[0]
  const road = myNotes.value.find((n) => (n.title || '').includes('路线图'))
  return road || myNotes.value[0] || null
})
// 只有真有阅读记录才叫「上次读到这里」；回退到自己的笔记就明说
const isRealRead = computed(() => !!readingList.value[0])
const lastReadSub = computed(() => {
  const r = lastRead.value
  if (!r) return ''
  const timeText = fmtDateTime(r.read_at || r.updated_at)
  if (isRealRead.value) return timeText ? t('上次读到这里 · {time}', { time: timeText }) : t('上次读到这里')
  return timeText ? t('最近的笔记 · {time}', { time: timeText }) : t('最近的笔记')
})
const recentUpdates = computed(() => {
  // P1'-12：最近更新排除已在“继续阅读”里的那一篇，别让同一标题上下重复出现
  const lr = lastRead.value
  const sameDoc = (a, b) => !!a && !!b && (
    (a.id != null && a.id === b.id) ||
    (a.public_id && a.public_id === b.public_id) ||
    (a.doc_id != null && a.doc_id === b.doc_id)
  )
  return [...myNotes.value]
    .filter(n => !sameDoc(n, lr))
    .sort((a, b) => new Date(b.updated_at || 0) - new Date(a.updated_at || 0))
    .slice(0, 4)
})

const go = (p) => router.push(p)
function goReview() {
  go(stats.value.due > 0 ? '/zhiyu/review' : '/zhiyu/notes')
}
function doSearch() {
  const q = searchText.value.trim()
  if (q) router.push({ path: '/zhiyu/docs', query: { search: q } })
}
function openDoc(doc) {
  const key = doc.public_id || doc.doc_id || doc.id
  // 直跳阅读器，不绕 /zhiyu/docs/:key 再重定向（少一次路由跳转）
  if (key) router.push('/zhiyu/notes/' + key)
}
function fmtDateTime(s) {
  if (!s) return ''
  const d = new Date(s)
  if (Number.isNaN(d.getTime())) return ''
  const now = new Date()
  const sameDay = (a, b) => a.getFullYear() === b.getFullYear()
    && a.getMonth() === b.getMonth() && a.getDate() === b.getDate()
  const yest = new Date(now)
  yest.setDate(now.getDate() - 1)
  const hm = `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
  if (sameDay(d, now)) return t('今天 {time}', { time: hm })
  if (sameDay(d, yest)) return t('昨天 {time}', { time: hm })
  return t('{m}月{d}日', { m: d.getMonth() + 1, d: d.getDate() })
}

let loadSeq = 0
const loadedOnce = ref(false)
async function loadAll() {
  if (!auth.isLogin) { loading.value = false; return }
  const seq = ++loadSeq
  // 已有简报时静默刷新：不闪骨架塌掉整页，旧数据留着看
  if (!loadedOnce.value) loading.value = true
  if (!loadedOnce.value) loadError.value = false
  // 三份互不依赖，并行拉（2026-12-27 性能批：此前串行瀑布，首屏等三趟）；
  // allSettled 各自失败不连坐，口径与串行版一致
  const [st, rd, dc] = await Promise.allSettled([
    api.get('/review/stats'),
    api.get('/reading-list'),
    api.get('/docs', { params: { scope: 'mine' } }),
  ])
  if (seq !== loadSeq) return // 旧请求后回来不盖新结果
  let okCount = 0
  if (st.status === 'fulfilled') {
    stats.value = st.value.data || stats.value
    statsKnown.value = true; okCount++
  } else if (!loadedOnce.value) statsKnown.value = false
  // 刷新失败留旧：已知数据不因一次断网变回「没加载出来」/假 0
  let readOk = false
  if (rd.status === 'fulfilled') { readingList.value = rd.value.data || []; readOk = true; okCount++ }
  if (dc.status === 'fulfilled') {
    myNotes.value = dc.value.data || []
    okCount++
    notesKnown.value = readOk || notesKnown.value
  } else if (!loadedOnce.value) notesKnown.value = false
  // 只有首屏三份全挂才整页报错；刷新全挂留旧简报，断网条已明说
  loadError.value = okCount === 0 && !loadedOnce.value
  if (okCount > 0) loadedOnce.value = true
  loading.value = false
}

onMounted(loadAll)
let offNet = null
onMounted(() => { offNet = onNetRecovered(() => loadAll()) })
onUnmounted(() => { if (offNet) offNet() })
</script>

<style scoped>
.digest {
  /* 宽屏随 --content-wide 放宽一档（2026-12-29），窄屏仍 880 */
  max-width: var(--content-wide);
  margin: 0 auto;
  /* P1-24：顶部留白 48px → P1-1 token（64px），清 60px 固定顶栏；
     审计原文说“补到 60px”，token 值 64px（≥60px 且与广场/书房同档收敛），
     手机 ≤860px 仍走 68px 规则（下方 @media 覆盖，不受影响）。 */
  padding: var(--page-pad-top) 40px 40px;
}
.dg-head {
  display: flex; align-items: flex-start; justify-content: space-between; gap: var(--sp-6);
  margin-bottom: 18px; padding-bottom: 16px;
  border-bottom: 1px solid var(--hairline, var(--border));
}
.dg-date {
  margin: 0 0 var(--sp-1); font-size: 32px; font-weight: var(--fw-bold); line-height: 1.15; letter-spacing: .02em;
  color: var(--text1);
  font-family: var(--font-display);
}
.dg-sub { margin: 0; font-size: 14px; color: var(--text2); }
.dg-head-right { display: flex; align-items: center; gap: var(--sp-3); padding-top: var(--sp-3); flex-shrink: 0; min-width: 0; }
.dg-search {
  display: flex; align-items: center; gap: var(--sp-2);
  width: 250px; padding: 9px var(--sp-4);
  border: 1px solid var(--border); border-radius: 999px;
  background: var(--card-bg); color: var(--text2);
}
.dg-search:focus-within { outline: 2px solid var(--brand-1); outline-offset: 2px; }
.dg-search .app-ic { width: 16px; height: 16px; flex-shrink: 0; }
.dg-search input {
  border: none; outline: none; background: transparent;
  width: 100%; min-width: 0; padding: 0;
  font-size: 14px; color: var(--text1);
}
.dg-search input::placeholder { color: var(--text2); }
.dg-bell {
  width: 40px; height: 40px; flex-shrink: 0;
  display: inline-flex; align-items: center; justify-content: center;
  border: 1px solid var(--border); border-radius: 50%;
  background: var(--card-bg); color: var(--text2); cursor: pointer;
}
.dg-bell:hover { color: var(--brand-1); border-color: var(--brand-1); }
.dg-bell .app-ic { width: 18px; height: 18px; }
/* 首页 AI 入口：顶栏撤掉后，手机端 AI 从这里进（桌面端有悬浮球，手机端没有） */
.dg-ai {
  width: 40px; height: 40px; flex-shrink: 0;
  display: inline-flex; align-items: center; justify-content: center;
  border: 1px solid var(--border); border-radius: 50%;
  background: var(--card-bg); color: var(--text1); cursor: pointer;
  font-size: var(--fs-md); font-weight: var(--fw-xbold); letter-spacing: .5px;
}
.dg-ai:hover { color: var(--brand-1); border-color: var(--brand-1); }
.dg-avatar {
  position: relative; width: 40px; height: 40px; flex-shrink: 0;
  /* 头像变椭圆根因：<button> 的 UA 默认 padding 是 1px 6px，之前没清；
     Element Plus 的 *{box-sizing:border-box} 下内容盒只剩 28×38，
     img 的 width/height:100% 按内容盒算就成了 28×38 竖椭圆。
     padding:0 让内容盒恢复 40×40；overflow:hidden 兜底裁掉溢出部分。 */
  padding: 0; overflow: hidden;
  border: none; border-radius: 50%;
  background: var(--tan-btn, #c08a4e); color: #fff;
  font-size: var(--fs-lg); font-weight: var(--fw-bold); cursor: pointer;
  font-family: var(--font-display);
  display: inline-flex; align-items: center; justify-content: center;
}
.dg-avatar img { display: block; width: 100%; height: 100%; object-fit: cover; border-radius: 50%; }
.dg-dot {
  position: absolute; right: -1px; bottom: -1px;
  width: 11px; height: 11px; border-radius: 50%;
  background: #22c55e; border: 2px solid var(--bg);
}

.dg-sec { margin-bottom: 20px; }
/* 区块之间用细线分隔，像报纸的栏目线 */
.dg-sec + .dg-sec { border-top: 1px solid var(--hairline, var(--border)); padding-top: 18px; }
/* 区块标题：kicker 式——小号衬线、宽字距、铜棕，后面一条细线拉满 */
.dg-h {
  margin: 0 0 var(--sp-3); font-size: 12.5px; font-weight: var(--fw-bold); letter-spacing: .28em; color: var(--brand-1);
  font-family: var(--font-display);
  display: flex; align-items: center; gap: var(--sp-3);
}
.dg-h::after { content: ''; flex: 1; height: 1px; background: var(--hairline, var(--border)); }
/* 区块体：不是卡片——上下细线夹住，无底色、无阴影、无圆角 */
.dg-card {
  border: none; border-top: 1px solid var(--hairline, var(--border)); border-bottom: 1px solid var(--hairline, var(--border));
  border-radius: 0; background: transparent; padding: 12px 2px; cursor: pointer;
  box-shadow: none;
}
.dg-card:hover .dg-row-title { color: var(--brand-1); }
.dg-meta { margin: 0; font-size: 13.5px; color: var(--text2); }
.dg-read { display: flex; align-items: center; gap: var(--sp-4); }
.dg-read-ic { color: var(--brand-1); display: inline-flex; flex-shrink: 0; }
.dg-read-ic .app-ic { width: 22px; height: 22px; }
.dg-read-body { flex: 1; min-width: 0; }
.dg-row-title {
  margin: 0 0 4px; font-size: 16px; font-weight: var(--fw-bold); color: var(--text1);
  font-family: var(--font-display);
}
.dg-link { flex-shrink: 0; font-size: 14px; color: var(--brand-1); white-space: nowrap; }
button.dg-link { min-height: 40px; display: inline-flex; align-items: center; padding: 0 4px; }
/* 最近更新的“查看全部”与空态的“写下第一篇”：button 当链接用，去掉按钮默认样式 */
.dg-all { background: none; border: none; padding: 0; cursor: pointer; font-family: inherit; letter-spacing: normal; }
.dg-empty { margin: 0; font-size: 13.5px; color: var(--text2); padding: var(--sp-2) 0; }
/* 骨架屏：暖纸灰块 + 呼吸（和广场同款，不用渐变） */
.dg-skel-wrap { display: flex; flex-direction: column; gap: 18px; padding-top: var(--sp-1); }
.dg-skel-sec { display: flex; flex-direction: column; gap: var(--sp-3); }
.dg-skel { display: block; border-radius: 6px; background: color-mix(in srgb, var(--text2) 16%, transparent); animation: dg-skel-pulse 1.4s ease-in-out infinite; }
.dg-skel-h { width: 72px; height: 14px; }
.dg-skel-card { width: 100%; height: 64px; border-radius: var(--r-md); }
@keyframes dg-skel-pulse { 0%, 100% { opacity: .55; } 50% { opacity: 1; } }
/* 加载失败：不假装“还没有”，给重试 */
.dg-load-error { text-align: center; padding: 32px 0; color: var(--text2); font-size: 14px; }
.dg-load-error p { margin: 0 0 var(--sp-4); }
.dg-retry { padding: 9px 22px; border-radius: 999px; border: 1px solid var(--brand-1); background: transparent; color: var(--brand-1); font-size: 14px; cursor: pointer; }
.dg-retry:hover { background: var(--brand-1); color: #fff; }
.dg-review-mid { font-size: 12.5px; color: var(--text2); }
.dg-tools { display: grid; grid-template-columns: repeat(4, 1fr); gap: var(--sp-3); }
.dg-tool {
  display: flex; flex-direction: column; align-items: center; gap: 6px;
  min-height: 44px; padding: 10px 6px; cursor: pointer;
  border: 1px solid var(--border); border-radius: var(--r-md);
  background: var(--card-bg); color: var(--text1); font-size: 13.5px; font-weight: var(--fw-semi);
}
.dg-tool:hover { color: var(--brand-1); border-color: color-mix(in srgb, var(--brand-1) 45%, transparent); }
.dg-tool .app-ic { width: 20px; height: 20px; color: var(--brand-1); }
.dg-review-unknown { cursor: default; }
@media (max-width: 560px) {
  /* 200% 缩放等效极窄：搜索框收缩到图标宽，AI/铃铛/头像不被裁出屏 */
  .dg-head-right { gap: var(--sp-2); }
  .dg-search { flex: 1 1 44px; min-width: 44px; padding: 9px 12px; }
  .dg-review-strip { flex-wrap: wrap; }
}
@media (max-width: 340px) {
  /* 极窄才收 2 列；390 手机保持四列，快捷入口一排露全、不变巨卡 */
  .dg-tools { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}

/* 最近更新：行与行之间只用细线，不用卡片包起来 */
.dg-list {
  border: none; border-radius: 0;
  background: transparent; padding: 0;
  box-shadow: none;
}
.dg-row {
  display: flex; align-items: center; gap: var(--sp-3);
  padding: 9px 0; border-bottom: 1px solid var(--hairline, rgba(130, 134, 162, .12));
  cursor: pointer;
}
.dg-row:last-child { border-bottom: none; }
.dg-row:hover .dr-name { color: var(--brand-1); }
.dr-ic { color: var(--text2); display: inline-flex; flex-shrink: 0; }
.dr-ic .app-ic { width: 17px; height: 17px; }
.dr-name {
  font-size: 15px; color: var(--text1); min-width: 0; flex: 1;
  font-family: var(--font-display);
}
.ellipsis { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }

.dg-review-strip {
  display: flex; align-items: center; justify-content: space-between; gap: var(--sp-4);
  width: 100%; padding: 12px var(--sp-1) 0; margin-top: var(--sp-1);
  border: none; border-top: 1px solid var(--hairline, var(--border));
  background: transparent; cursor: pointer; text-align: left;
}
.dg-review-left {
  display: inline-flex; align-items: center; gap: 10px;
  font-size: var(--fs-base); font-weight: var(--fw-semi); color: var(--text1);
}
.dg-review-left .app-ic { width: 17px; height: 17px; color: var(--brand-1); }
.dg-review-right { font-size: 14px; color: var(--brand-1); white-space: nowrap; }

@media (max-width: 300px) {
  .dg-head-right { gap: 5px; }
  .dg-search { flex-basis: 32px; min-width: 32px; padding: 8px 10px; }
  .dg-ai, .dg-bell, .dg-avatar { width: 36px; height: 36px; }
}
@media (max-width: 860px) {
  .digest { padding: var(--sp-4) var(--sp-4) 80px; /* 顶栏已撤：不再让 52px 固定栏 */ }
  .dg-head { flex-direction: column; gap: var(--sp-4); }
  .dg-date { font-size: 26px; }
  .dg-head-right { width: 100%; padding-top: 0; }
  .dg-search { flex: 1; width: auto; }
}
</style>
