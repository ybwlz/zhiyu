<!-- 今日简报：登录后的落点，也是点 logo 回到的「家」。
     它不是导航里的一项——左侧栏没有「总览」，只有内容 / 学习 / 更多。
     只讲四件事：今日一问、继续阅读、最近更新、今日待复习。 -->
<template>
  <div class="digest">
    <header class="dg-head">
      <p class="dg-date">{{ dateText }}</p>
      <h1 class="dg-title">今日简报</h1>
      <p class="dg-sub">今天，心情平静，适合记录与思考</p>
    </header>

    <section class="dg-sec">
      <h2 class="dg-h"><AppIcon name="pen" />今日一问</h2>
      <div v-if="dailyQ" class="dg-card dg-q" @click="go('/zhiyu/daily')">
        <p class="dg-q-title">{{ dailyQ.title }}</p>
        <p class="dg-meta">{{ dailyQ.answer_count || 0 }} 人已回答 · 去回答 →</p>
      </div>
      <p v-else class="dg-empty">今天还没有一问</p>
    </section>

    <section class="dg-sec">
      <h2 class="dg-h"><AppIcon name="book-open" />继续阅读</h2>
      <div v-if="lastRead" class="dg-card" @click="openDoc(lastRead)">
        <p class="dg-row-title">{{ lastRead.title }}</p>
        <p class="dg-meta">上次读到这里 · 打开 →</p>
      </div>
      <p v-else class="dg-empty">暂无阅读记录，去阅览室逛逛</p>
    </section>

    <section class="dg-sec">
      <h2 class="dg-h"><AppIcon name="clock" />最近更新</h2>
      <div v-if="recentUpdates.length" class="dg-list">
        <div
          v-for="n in recentUpdates"
          :key="n.id"
          class="dg-row"
          @click="openDoc(n)"
        >
          <span class="dr-name ellipsis">{{ n.title }}</span>
          <span class="dg-meta">{{ fmtDate(n.updated_at) }}</span>
        </div>
      </div>
      <p v-else class="dg-empty">还没有笔记，写下第一篇吧</p>
    </section>

    <button
      v-if="stats.due > 0"
      class="dg-review-strip"
      type="button"
      @click="go('/zhiyu/review')"
    >🔁 今日待复习 {{ stats.due }} 篇 →</button>
    <p v-else class="dg-review-strip plain">今日无待复习，去广场逛逛吧</p>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import api from '@/utils/api.js'
import { useAuthStore } from '@/stores/auth.js'
import AppIcon from '@/components/AppIcon.vue'

const router = useRouter()
const auth = useAuthStore()

const stats = ref({ due: 0, done_today: 0, streak: 0, reviewed_total: 0 })
const readingList = ref([])
const dailyQ = ref(null)
const myNotes = ref([])

const dateText = computed(() => {
  const d = new Date()
  const week = ['日', '一', '二', '三', '四', '五', '六'][d.getDay()]
  return `${d.getMonth() + 1} 月 ${d.getDate()} 日 · 周${week}`
})
// 没有阅读记录时，先读总索引（学习路线图），再退到最近一篇自己的笔记
const lastRead = computed(() => {
  if (readingList.value[0]) return readingList.value[0]
  const road = myNotes.value.find((n) => (n.title || '').includes('路线图'))
  return road || myNotes.value[0] || null
})
const recentUpdates = computed(() => [...myNotes.value]
  .sort((a, b) => new Date(b.updated_at || 0) - new Date(a.updated_at || 0))
  .slice(0, 5))

const go = (p) => router.push(p)
function openDoc(doc) {
  const key = doc.public_id || doc.doc_id || doc.id
  if (key) router.push('/zhiyu/docs/' + key)
}
function fmtDate(s) {
  if (!s) return ''
  const d = new Date(s)
  if (Number.isNaN(d.getTime())) return ''
  return `${d.getMonth() + 1} 月 ${d.getDate()} 日`
}

async function loadAll() {
  if (!auth.isLogin) return
  try { stats.value = (await api.get('/review/stats')).data || stats.value } catch (e) { /* 忽略 */ }
  try { readingList.value = (await api.get('/reading-list')).data || [] } catch (e) { /* 忽略 */ }
  try {
    const r = await api.get('/docs', { params: { scope: 'mine' } })
    myNotes.value = r.data || []
  } catch (e) { /* 忽略 */ }
  try {
    const r = await api.get('/daily/today')
    dailyQ.value = r.data?.question || null
  } catch (e) { dailyQ.value = null }
}

onMounted(loadAll)
</script>

<style scoped>
.digest {
  max-width: 860px;
  margin: 0 auto;
  padding: 44px 28px 64px;
}
.dg-head { margin-bottom: 30px; }
.dg-date { margin: 0 0 6px; font-size: 13px; color: var(--text2); }
.dg-title { margin: 0 0 6px; font-size: 32px; font-weight: 800; color: var(--text1); font-family: var(--font-display, "Noto Serif SC", "Songti SC", "STSong", serif); letter-spacing: .02em; }
.dg-sub { margin: 0; font-size: 14px; color: var(--text2); }

.dg-sec { margin-bottom: 30px; }
.dg-h { margin: 0 0 12px; font-size: 16px; font-weight: 700; color: var(--text1); font-family: var(--font-display, "Noto Serif SC", "Songti SC", "STSong", serif); display: flex; align-items: center; gap: 8px; }
.dg-h .app-ic { width: 17px; height: 17px; color: var(--brand-1); }
.dg-card {
  border: 1px solid var(--border); border-radius: 16px;
  background: var(--btn-bg); padding: 20px 22px; cursor: pointer;
}
.dg-card:hover { border-color: color-mix(in srgb, var(--brand-1) 45%, transparent); }
.dg-q-title, .dg-row-title {
  margin: 0 0 8px; font-size: 17px; font-weight: 700; color: var(--text1);
}
.dg-meta { margin: 0; font-size: 13px; color: var(--text2); }
.dg-empty { margin: 0; font-size: 13.5px; color: var(--text2); padding: 8px 0; }

.dg-list {
  border: 1px solid var(--border); border-radius: 16px;
  background: var(--btn-bg); padding: 6px 20px;
}
.dg-row {
  display: flex; align-items: center; justify-content: space-between; gap: 12px;
  padding: 13px 0; border-bottom: 1px solid rgba(130, 134, 162, .12);
  cursor: pointer;
}
.dg-row:last-child { border-bottom: none; }
.dg-row:hover .dr-name { color: var(--brand-1); }
.dr-name { font-size: 14.5px; color: var(--text1); min-width: 0; }
.ellipsis { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }

.dg-review-strip {
  display: block; width: 100%; text-align: left;
  padding: 15px 22px; border-radius: 14px; cursor: pointer;
  border: 1px solid color-mix(in srgb, var(--brand-1) 40%, transparent);
  background: color-mix(in srgb, var(--brand-1) 9%, transparent);
  color: var(--brand-1); font-size: 14.5px; font-weight: 600;
}
.dg-review-strip.plain {
  text-align: center; cursor: default;
  border-color: var(--border); background: transparent; color: var(--text2);
}

@media (max-width: 860px) {
  .digest { padding: 24px 16px 80px; }
  .dg-title { font-size: 24px; }
}
</style>
