<template>
  <div class="kb-home">
    <!-- 固定纸纹层 -->
    <div class="lh-grain" aria-hidden="true"></div>

    <div class="lh-main">
      <!-- ═══════ Hero：刊头式 ═══════ -->
      <section class="lh-hero">
        <div class="lh-hero-inner">
          <div class="lh-hero-copy">
            <p class="lh-kicker"><span class="lh-kicker-rule"></span>{{ $t('知屿') }} · {{ site.kicker }}</p>
            <h1 class="lh-title">{{ $t('把散落的笔记，') }}<br /><span class="lh-title-line">{{ $t('变成') }}<em>{{ $t('记得住') }}</em>{{ $t('的知识') }}<span class="lh-seal" aria-hidden="true">屿</span></span></h1>
            <p class="lh-tagline">{{ $t('为考研与自学者做的个人知识库——按科目成岛，公式代码随手记，AI 只基于你的笔记作答，复习到了自动提醒。') }}</p>
            <p class="lh-desc">{{ $t(site.desc) }}</p>

            <div class="lh-cta">
              <template v-if="auth.isLogin">
                <router-link to="/zhiyu/learn" class="lh-btn solid">{{ $t('进入知识库') }} <HomeIcon name="arrow" /></router-link>
                <router-link to="/download" class="lh-btn">{{ $t('下载客户端') }}</router-link>
              </template>
              <template v-else>
                <router-link to="/zhiyu/notes" class="lh-btn solid">{{ $t('打开网页版') }} <HomeIcon name="arrow" /></router-link>
                <router-link to="/download" class="lh-btn">{{ $t('下载客户端') }}</router-link>
              </template>
            </div>

            <p class="lh-stats">
              <span><b>{{ statsFailed || !statsLoaded ? '—' : stats.docs }}</b> {{ $t('篇公开笔记') }}</span><i></i>
              <span><b>{{ statsFailed || !statsLoaded ? '—' : stats.subjects }}</b> {{ $t('个科目') }}</span><i></i>
              <span><b>{{ statsFailed || !statsLoaded ? '—' : stats.days }}</b> {{ $t('天积累') }}</span>
            </p>
          </div>

          <!-- 右：当前版本界面截图（墨白主题，示例数据） -->
          <div class="lh-hero-art">
            <figure class="lh-shot-frame">
              <div class="lh-shot-bar"><i></i><i></i><i></i><span>zhiyur.cn · {{ $t('首页') }}</span></div>
              <img class="lh-shot-img" :src="shotDigest" :alt="$t('知屿首页（墨白主题）：继续阅读、最近更新与今日待复习')" />
              <figcaption class="lh-shot-cap">{{ $t('界面示意 · 首页（墨白主题，示例数据）——今天该看什么，一打开就知道') }}</figcaption>
            </figure>
            <div class="lh-chip c1">
              <AppIcon name="pen" />
              <div><b>Markdown</b><i>{{ $t('公式 · 代码 · 批注') }}</i></div>
            </div>
            <div class="lh-chip c2">
              <AppIcon name="chat" />
              <div><b>{{ $t('AI 助手') }}</b><i>{{ $t('基于你的笔记作答') }}</i></div>
            </div>
          </div>
        </div>
        <p class="lh-scroll">{{ $t('向下滚动') }}<span class="lh-scroll-line"></span></p>
      </section>

      <!-- ═══════ 宣言 ═══════ -->
      <section class="lh-mani reveal">
        <p class="lh-mani-label">{{ $t('MANIFESTO · 写给爱记录的人') }}</p>
        <p class="lh-mani-text">{{ $t('把散落的笔记、截图与灵感，') }}<em>{{ $t('汇成一座') }}</em>{{ $t('属于自己的知识岛。') }}</p>
        <p class="lh-mani-sub">{{ $t('写下来、理清楚、记得住。知屿不替你思考，只替你把思考留住。') }}</p>
      </section>

      <!-- ═══════ 科目图谱：目录式 ═══════ -->
      <section class="lh-index reveal" id="subjects">
        <header class="lh-sec-head">
          <p class="lh-sec-kicker">{{ $t('01 — SUBJECTS · 科目图谱') }}</p>
          <h2 class="lh-sec-title">{{ $t('知识，按科目成岛') }}</h2>
          <p class="lh-sec-desc">{{ $t('按科目组织你的知识版图，点任意一科，去广场看看大家在写什么。') }}</p>
        </header>
        <div class="lh-index-groups">
          <div class="lh-group" v-for="group in subjects" :key="group.group">
            <h3 class="lh-group-name">{{ $t(group.group) }}</h3>
            <p class="lh-group-desc">{{ $t(group.desc) }}</p>
            <ul class="lh-sub-list">
              <li v-for="card in group.cards" :key="card.name">
                <button type="button" class="lh-sub-row" @click="goSubject(card.name)">
                  <span class="lh-sub-name">{{ $t(card.name) }}</span>
                  <span class="lh-sub-desc">{{ $t(card.desc) }}</span>
                  <span v-if="subjectCount(card.name) > 0" class="lh-sub-count">{{ $t('{n} 篇', { n: subjectCount(card.name) }) }}</span>
                  <HomeIcon name="arrow" class="lh-sub-arrow" />
                </button>
              </li>
            </ul>
          </div>
          <div class="lh-group lh-group-more">
            <button type="button" class="lh-more-card" @click="router.push('/zhiyu/docs')">
              <span class="lh-more-kicker">{{ $t('知识库') }}</span>
              <span class="lh-more-title">{{ $t('全部文档') }}</span>
              <span class="lh-more-desc">{{ $t('浏览知识库中的所有笔记，按分类快速定位。') }}</span>
              <span class="lh-more-go">{{ $t('前往阅览室') }} <HomeIcon name="arrow" /></span>
            </button>
          </div>
        </div>
      </section>

      <!-- ═══════ 功能一览：编号索引 ═══════ -->
      <section class="lh-feats reveal" id="features">
        <header class="lh-sec-head">
          <p class="lh-sec-kicker">{{ $t('02 — CAPABILITIES · 功能一览') }}</p>
          <h2 class="lh-sec-title">{{ $t('为“记得住”而做的八件事') }}</h2>
          <p class="lh-sec-desc">{{ $t('精选核心能力；完整介绍与界面示意见「功能」页。') }}</p>
        </header>
        <ol class="lh-feat-list">
          <li class="lh-feat" v-for="(feat, i) in features" :key="feat.title">
            <span class="lh-feat-no">{{ String(i + 1).padStart(2, '0') }}</span>
            <span class="lh-feat-ic"><AppIcon :name="featIcon(feat.title)" /></span>
            <div class="lh-feat-body">
              <h3 class="lh-feat-title">{{ $t(feat.title) }}<span class="lh-feat-tag">{{ $t(feat.tag) }}</span></h3>
              <p class="lh-feat-desc">{{ $t(feat.desc) }}</p>
            </div>
          </li>
        </ol>
        <div class="lh-feat-cta">
          <router-link to="/features" class="lh-btn solid">{{ $t('查看全部功能') }}</router-link>
          <router-link to="/download" class="lh-btn">{{ $t('下载客户端') }}</router-link>
        </div>
      </section>

      <!-- ═══════ 最近更新：横线列表 ═══════ -->
      <section class="lh-recent reveal">
        <header class="lh-sec-head">
          <p class="lh-sec-kicker">{{ $t('03 — RECENT · 最近更新') }}</p>
          <h2 class="lh-sec-title">{{ $t('最近写下的') }}</h2>
          <p class="lh-sec-desc">{{ $t('知识库最新收录与修订的笔记。') }}</p>
        </header>
        <div v-if="loading" class="lh-empty">{{ $t('加载中…') }}</div>
        <div v-else-if="statsFailed" class="lh-empty">{{ $t('数据没加载出来，可能是网络问题。') }}<button type="button" class="lh-retry" @click="loadStats">{{ $t('重新加载') }}</button></div>
        <div v-else-if="recentDocs.length === 0" class="lh-empty">{{ $t('还没有公开笔记') }}</div>
        <ul v-else class="lh-recent-list">
          <li v-for="doc in recentDocs.slice(0, 6)" :key="doc.public_id || doc.id">
            <a class="lh-recent-row" href="#" @click.prevent="goDoc(doc)">
              <span class="lh-recent-type">{{ $t(doc.type || '笔记') }}</span>
              <span class="lh-recent-title">{{ doc.title }}</span>
              <span class="lh-recent-date">{{ fmtDate(doc.updated_at || doc.created_at) }}</span>
              <HomeIcon name="arrow" class="lh-recent-arrow" />
            </a>
          </li>
        </ul>
      </section>

      <!-- ═══════ 大家在写什么：真实公开笔记墙（社会证明，不编评价） ═══════ -->
      <section class="lh-voices reveal">
        <header class="lh-sec-head">
          <p class="lh-sec-kicker">{{ $t('04 — VOICES · 大家在写什么') }}</p>
          <h2 class="lh-sec-title">{{ $t('没有编造的评价，只有真实的笔记') }}</h2>
          <p class="lh-sec-desc">{{ $t('下面是知识库里真实的公开笔记，来自真实作者——点任意一篇，去看看他们是怎么记的。') }}</p>
        </header>
        <div v-if="wallDocs.length === 0" class="lh-empty">{{ statsFailed ? $t('数据没加载出来，稍后再来看看') : $t('还没有公开笔记') }}</div>
        <div v-else class="lh-voice-grid">
          <article v-for="doc in wallDocs" :key="doc.public_id || doc.id" class="lh-voice-card">
            <a class="lh-voice-link" href="#" @click.prevent="goDoc(doc)">
              <p class="lh-voice-top"><span class="lh-voice-type">{{ $t(doc.type || '笔记') }}</span><span class="lh-voice-date">{{ fmtDate(doc.updated_at || doc.created_at) }}</span></p>
              <h3 class="lh-voice-title">{{ doc.title }}</h3>
              <p class="lh-voice-meta">
                <span class="lh-voice-author">{{ doc.author_nickname || doc.author_username || $t('知屿用户') }}</span>
                <span class="lh-voice-num"><AppIcon name="heart" />{{ doc.likes_count || 0 }}</span>
                <span class="lh-voice-num"><AppIcon name="chat" />{{ doc.comments_count || 0 }}</span>
              </p>
            </a>
          </article>
        </div>
      </section>

      <!-- ═══════ 社区数据：安静的数字 ═══════ -->
      <section class="lh-comm reveal">
        <p class="lh-sec-kicker">{{ $t('05 — COMMUNITY · 社区数据') }}</p>
        <p class="lh-comm-text">{{ $t('知屿正在生长的足迹——只统计总量，不公开任何个人行为。') }}</p>
        <div class="lh-comm-stats">
          <div class="lh-comm-stat"><b>{{ statsFailed || !statsLoaded ? '—' : communityStats.notes }}</b><span>{{ $t('篇公开笔记') }}</span></div>
          <div class="lh-comm-stat"><b>{{ statsFailed || !statsLoaded ? '—' : communityStats.likes }}</b><span>{{ $t('次点赞') }}</span></div>
          <div class="lh-comm-stat"><b>{{ statsFailed || !statsLoaded ? '—' : communityStats.favorites }}</b><span>{{ $t('次收藏') }}</span></div>
          <div class="lh-comm-stat"><b>{{ statsFailed || !statsLoaded ? '—' : communityStats.comments }}</b><span>{{ $t('条评论') }}</span></div>
          <div class="lh-comm-stat"><b>{{ statsFailed || !statsLoaded ? '—' : communityStats.downloads }}</b><span>{{ $t('次笔记下载') }}</span></div>
        </div>
      </section>

      <!-- ═══════ 下载：深色版块 ═══════ -->
      <section class="lh-dl reveal" id="download">
        <div class="lh-dl-inner">
          <div class="lh-dl-copy">
            <p class="lh-sec-kicker">{{ $t('06 — DOWNLOAD · 三端同行') }}</p>
            <h2 class="lh-sec-title">{{ $t('随身带着你的岛') }}</h2>
            <p class="lh-sec-desc">{{ $t('网页、Windows、Android 共用一套云端知识库，在哪里写下，都在哪里找得到。') }}</p>
            <router-link to="/guide" class="lh-dl-guide">{{ $t('先看使用引导') }} <HomeIcon name="arrow" /></router-link>
          </div>
          <div class="lh-dl-cards">
            <div class="lh-dl-card" :class="{ 'is-recommended': recommendedPlat === 'web' }">
              <span v-if="recommendedPlat === 'web'" class="lh-dl-reco">{{ $t('推荐') }}</span>
              <span class="lh-dl-ic"><AppIcon name="globe" /></span>
              <h3>{{ $t('网页版') }}</h3>
              <p>{{ $t('无需安装，打开即用') }}</p>
              <router-link :to="auth.isLogin ? '/zhiyu/learn' : '/zhiyu/notes'" class="lh-dl-btn">{{ $t('打开网页版') }}</router-link>
            </div>
            <div class="lh-dl-card">
              <span v-if="isWinStale" class="lh-dl-reco">{{ $t('旧版') }}</span>
              <span v-else-if="dlInfoFailed" class="lh-dl-reco">{{ $t('未确认') }}</span>
              <span class="lh-dl-ic"><HomeIcon name="monitor" /></span>
              <h3>Windows</h3>
              <p v-if="isWinStale">{{ $t('旧版安装包') }}<span v-if="winBuild"> · build {{ winBuild }}</span><span v-if="winUpdated"> · {{ $t('更新于 {date}', { date: winUpdated }) }}</span>{{ $t('，功能比手机版旧；电脑上先用网页版是最新功能') }}</p>
              <p v-else-if="dlInfoFailed">{{ $t('没确认到最新版本，这个安装包可能是旧版；去下载页能重新确认，电脑上先用网页版是最新功能') }}</p>
              <p v-else>{{ $t('安装版{size}，也有绿色免安装版', { size: setupSize ? ' ' + setupSizeLabel : '' }) }}</p>
              <a class="lh-dl-btn" :href="setupUrl" download>{{ $t('下载安装版') }}</a>
              <a class="lh-dl-link" :href="zipUrl" download>{{ $t('绿色免安装 zip') }}</a>
            </div>
            <div class="lh-dl-card" :class="{ 'is-recommended': recommendedPlat === 'android' }">
              <span v-if="recommendedPlat === 'android'" class="lh-dl-reco">{{ $t('推荐') }}</span>
              <span class="lh-dl-ic"><HomeIcon name="phone" /></span>
              <h3>Android</h3>
              <p>{{ $t('测试包，数据与网页版互通') }}<span v-if="androidBuild"> · build {{ androidBuild }}</span></p>
              <a class="lh-dl-btn" :href="androidUrl" :download="androidIsApk">{{ androidIsApk ? $t('下载 APK') : $t('去下载页') }}</a>
            </div>
          </div>
        </div>
      </section>

      <!-- ═══════ 页脚 ═══════ -->
      <footer class="lh-footer">
        <div class="lh-foot-main">
          <div class="lh-foot-brand">
            <p class="lh-foot-name"><span class="lh-seal-xs" aria-hidden="true">屿</span>{{ $t('知屿 · 个人知识库') }}</p>
            <p class="lh-foot-slogan">{{ $t('把散落的笔记、截图与灵感，汇成一座属于自己的知识岛') }}</p>
            <p class="lh-foot-mail">{{ $t('联系我们：') }}<a :href="'mailto:' + contactEmail">{{ contactEmail }}</a></p>
          </div>
          <div class="lh-foot-links">
            <router-link to="/terms" class="lh-foot-link">{{ $t('服务条款') }}</router-link>
            <router-link to="/privacy" class="lh-foot-link">{{ $t('隐私协议') }}</router-link>
            <router-link to="/guide" class="lh-foot-link">{{ $t('使用引导') }}</router-link>
            <router-link to="/changelog" class="lh-foot-link">{{ $t('更新日志') }}</router-link>
            <router-link to="/download" class="lh-foot-link">{{ $t('下载客户端') }}</router-link>
            <router-link to="/contact" class="lh-foot-link">{{ $t('联系我们') }}</router-link>
          </div>
        </div>
        <div class="lh-foot-copy">{{ $t('© 2026 知屿 · 保留所有权利') }}</div>
        <div v-if="siteConfig.icp_no || siteConfig.gongan_no" class="lh-foot-beian">
          <a v-if="siteConfig.icp_no" class="lh-beian-link" :href="siteConfig.icp_link || 'https://beian.miit.gov.cn/'" target="_blank" rel="noopener">{{ siteConfig.icp_no }}</a>
          <a v-if="siteConfig.gongan_no" class="lh-beian-link" :href="gonganHref" target="_blank" rel="noopener">
            <img class="lh-beian-icon" :src="gonganIcon" :alt="$t('公安备案')" />{{ siteConfig.gongan_no }}
          </a>
        </div>
      </footer>
    </div>
  </div>
</template>
<script setup>
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { useRouter } from 'vue-router'
import { kbConfig } from '@/constants/homeConfig.js'
import { useFileListStore } from '@/stores/fileList.js'
import { storeToRefs } from 'pinia'
import api from '@/utils/api.js'
import { useAuthStore } from '@/stores/auth.js'
import AppIcon from '@/design/AppIcon.vue'
import HomeIcon from '@/views/HomeIcon.vue'
import { fetchVersionInfo, fetchChecksums, downloadFileUrl, sizeText, sizeMbText, winStale, fetchFileUpdated } from '@/utils/downloads.js'
import { t } from '@/i18n/index.js'

const router = useRouter()
const { site, subjects, features } = kbConfig
const auth = useAuthStore()

// 功能图标：emoji → 细线图标映射（AppIcon 已有）
const featIconMap = {
  'AI 助手': 'chat',
  'Markdown 编辑': 'pen',
  '图片与文件入库': 'doc',
  '全文检索': 'search',
  '科目与标签': 'folder',
  '间隔复习': 'hourglass',
  '批注与涂鸦': 'book-open',
  '多端同步': 'refresh',
}
const featIcon = (title) => featIconMap[title] || 'doc'

// 下载地址：与 /download 页同一来源（version.json），不写死文件名——
// 曾写死 zhiyu-android-debug.apk，包下线后首页安卓按钮一直 404。
// 版本信息没拉到时安卓按钮先去下载页（那里明说可重试），不摆死链。
const setupUrl = downloadFileUrl('知屿安装器.exe')
const zipUrl = ref(downloadFileUrl('zhiyu-win32-x64.zip'))
const androidUrl = ref('/download')
const androidIsApk = computed(() => androidUrl.value !== '/download')
const androidBuild = ref(0)
const winBuild = ref(0)
const winUpdated = ref('')
const isWinStale = computed(() => winStale(winBuild.value, androidBuild.value))
const checksums = ref({})
const dlInfoFailed = ref(false)
const setupSize = computed(() => sizeText(checksums.value, '知屿安装器.exe'))
const setupSizeLabel = computed(() => { const s = sizeMbText(checksums.value, '知屿安装器.exe'); return s ? t('约 ') + s : '' })
async function loadDownloadInfo() {
  try {
    const j = await fetchVersionInfo()
    androidBuild.value = j.androidBuild
    winBuild.value = j.winBuild
    if (winStale(j.winBuild, j.androidBuild)) fetchFileUpdated(downloadFileUrl('zhiyu-win32-x64.zip')).then(d => { winUpdated.value = d })
    if (j.apkUrl) androidUrl.value = j.apkUrl
    if (j.winUrl) zipUrl.value = j.winUrl
    dlInfoFailed.value = false
  } catch { dlInfoFailed.value = true /* 安卓留在 /download 入口，Windows 卡明说未确认 */ }
  try { checksums.value = await fetchChecksums() } catch { /* 大小读不到就不显示 */ }
}
const contactEmail = kbConfig.contact?.email || '505340458@qq.com'

// 按当前设备推荐下载项：安卓手机 → 安卓 APK，Windows 电脑 → 安装版，
// 其余（iPhone / iPad / Mac / 其他）→ 网页版（免安装，打开即用）
const recommendedPlat = computed(() => {
  const ua = (typeof navigator !== 'undefined' ? navigator.userAgent : '') || ''
  if (/Android/i.test(ua)) return 'android'
  // Windows 包是旧版，不标推荐；电脑上推荐先用网页版（最新功能）
  return 'web'
})

// Hero 界面图：当前版本墨白主题实截（示例数据），随界面大改同步重截，不用旧主题图冒充现状
const shotDigest = '/shots/shot-learn.jpg'

// ── 数据 ───────────────────────────────────────────────────
const store = useFileListStore()
const { fileListData, typesData, loading } = storeToRefs(store)

const subjectCount = (name) => {
  if (!Array.isArray(fileListData.value)) return 0
  return fileListData.value.filter((d) => d.type === name).length
}

// 社区数据只算公开笔记：/api/docs 是 mixed 口径（公开+自己的含私密），
// 登录后把自己私密笔记算进「社区数据」还列出私密标题，是口径造假。
const publicDocs = computed(() => (Array.isArray(fileListData.value) ? fileListData.value : []).filter((d) => d.visibility === 'public'))
const statsFailed = ref(false)
const statsLoaded = ref(false)
async function loadStats() {
  statsFailed.value = (await store.fetchDocs()) === '获取失败'
  statsLoaded.value = true
}
const communityStats = computed(() => {
  const all = publicDocs.value
  const sum = (k) => all.reduce((a, d) => a + (Number(d[k]) || 0), 0)
  return {
    notes: all.length,
    likes: sum('likes_count'),
    favorites: sum('favorites_count'),
    comments: sum('comments_count'),
    downloads: sum('downloads_count'),
  }
})

const siteConfig = ref({})
async function loadSiteConfig() {
  try { siteConfig.value = (await api.get('/site-config')).data || {} } catch (e) { /* 忽略 */ }
}
// 公安备案：图标随项目打包（官方图标本地化，不依赖外链）
const gonganIcon = '/gongan-beian.png'
// 链接优先级：后台填的「公安链接」> 用备案号按官方规则自动拼 > 官方查询首页
const gonganHref = computed(() => {
  if (siteConfig.value.gongan_link) return siteConfig.value.gongan_link
  const code = String(siteConfig.value.gongan_no || '').replace(/\D/g, '')
  return code
    ? `https://beian.mps.gov.cn/#/query/webSearch?code=${code}`
    : 'https://beian.mps.gov.cn/'
})

const stats = computed(() => {
  const docs = publicDocs.value
  // 科目数是公开笔记里真实出现的科目数，不是配置卡片数——
  // 以前拿 homeConfig 的卡片总数冒充社区数据，永远不变。
  const subjCount = new Set(docs.map((d) => (d.type || '').trim()).filter(Boolean)).size
  let days = 1
  if (docs.length > 0) {
    const dates = docs.map((d) => d.created_at || d.updated_at).filter(Boolean).map((s) => new Date(s.replace(' ', 'T')).getTime()).filter(Number.isFinite)
    if (dates.length > 0) {
      days = Math.max(1, Math.floor((Date.now() - Math.min(...dates)) / 86400000))
    }
  }
  return { docs: docs.length, subjects: subjCount, days }
})

const recentDocs = computed(() => {
  const docs = [...publicDocs.value]
  return docs
    .sort((a, b) => (b.updated_at || b.created_at || '').localeCompare(a.updated_at || a.created_at || ''))
    .slice(0, 12)
})

// 大家在写什么：只取公开笔记，按（点赞×2 + 收藏×3 + 评论）取前 6 篇；不编造评价
const wallDocs = computed(() => {
  const docs = Array.isArray(fileListData.value) ? [...fileListData.value] : []
  const score = (d) => (Number(d.likes_count) || 0) * 2 + (Number(d.favorites_count) || 0) * 3 + (Number(d.comments_count) || 0)
  return docs.filter((d) => d.visibility === 'public').sort((a, b) => score(b) - score(a)).slice(0, 6)
})

const fmtDate = (s) => (s || '').slice(0, 10)

// ── 跳转 ───────────────────────────────────────────────────
const goSubject = (name) => router.push({ path: '/zhiyu/notes', query: { type: name } })
const goDoc = (doc) => router.push(`/zhiyu/docs/${doc.public_id || doc.id}`)

// ── 滚动渐现 ───────────────────────────────────────────────
let io = null
onMounted(() => {
  loadStats()
  loadSiteConfig()
  loadDownloadInfo()
  io = new IntersectionObserver((entries) => {
    entries.forEach((e) => {
      if (e.isIntersecting) {
        e.target.classList.add('in')
        io.unobserve(e.target)
      }
    })
  }, { threshold: 0.08 })
  document.querySelectorAll('.kb-home .reveal').forEach((el) => io.observe(el))
})
onUnmounted(() => {
  if (io) io.disconnect()
})
</script>
<style scoped>
/* ══════════════════════════════════════════════════════════
   官网介绍页 · 专属视觉（跟随全局主题）
   编辑感暖纸：巨衬线刊头、细线、留白、朱红印章。
   全部色板只定义在 .kb-home 上，不动全局主题变量；
   色值一律取全局主题变量（--bg/--text1/--brand-* 等）或
   theme.js 里按主题补的官网变量（--seal/--home-panel/--solid-btn-*），
   组件内不再写死 hex——切主题时整页跟着走。
   ══════════════════════════════════════════════════════════ */
.kb-home {
  --lh-bg: var(--bg);
  --lh-bg-soft: var(--bg-soft);
  --lh-card: var(--card-bg);
  --lh-ink: var(--text1);
  --lh-ink2: color-mix(in srgb, var(--text1) 80%, transparent);
  --lh-mute: var(--text2);
  --lh-line: var(--border);
  --lh-copper: var(--brand-1);
  --lh-copper2: var(--brand-2);
  --lh-gold: var(--brand-3);
  --lh-seal: var(--seal);
  --lh-dark: var(--home-panel);
  --lh-serif: var(--font-display);
  position: relative;
  min-height: 100vh;
  background: var(--lh-bg);
  color: var(--lh-ink);
  overflow-x: clip;
}
/* 星空 / 蓝天主题：官网整页底色透明，让全局背景透出来
   （星空的星空画布+星云+流星、蓝天的太阳+白云+光晕）。
   之前 .kb-home 铺了一层不透明的 --lh-bg，星空被盖成纯黑、蓝天只剩一片平色；
   卡片（截图框、功能卡）自带 --lh-card 底色，文字可读性不受影响。 */
html[data-theme="sky"] .kb-home { background: transparent; }
.lh-grain {
  position: fixed;
  inset: 0;
  z-index: 60;
  pointer-events: none;
  opacity: .045;
  background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='160' height='160'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='0.9' numOctaves='2'/%3E%3C/filter%3E%3Crect width='160' height='160' filter='url(%23n)' opacity='0.6'/%3E%3C/svg%3E");
}
.lh-main { position: relative; z-index: 1; }
.kb-home :deep(.app-ic) { width: 20px; height: 20px; }
.kb-home :deep(svg) { flex: none; }

/* 滚动渐现 */
.reveal { opacity: 0; transform: translateY(26px); transition: opacity .8s ease, transform .8s ease; }
.reveal.in { opacity: 1; transform: none; }
@keyframes lh-in { from { opacity: 0; transform: translateY(16px); } to { opacity: 1; transform: none; } }

/* ═══════════ 通用：按钮 / 章节头 ═══════════ */
.lh-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: var(--sp-2);
  min-height: 44px; box-sizing: border-box;
  padding: 10px 22px;
  border-radius: 999px;
  font-size: var(--fs-base);
  font-weight: var(--fw-bold);
  text-decoration: none;
  color: var(--lh-ink);
  border: 1px solid color-mix(in srgb, var(--brand-1) 35%, transparent);
  background: transparent;
  cursor: pointer;
  transition: transform .22s ease, box-shadow .22s ease, border-color .22s ease, background .22s ease;
}
.lh-btn :deep(svg) { width: 16px; height: 16px; transition: transform .22s ease; }
.lh-btn:hover :deep(svg) { transform: translateX(3px); }
.lh-btn.solid {
  background: var(--solid-btn-bg);
  border-color: transparent;
  color: var(--solid-btn-text);
  box-shadow: var(--shadow-1);
}
.lh-btn.solid:hover { background: var(--solid-btn-hover); transform: translateY(-2px); }
.lh-btn:not(.solid):hover { border-color: var(--lh-copper); background: color-mix(in srgb, var(--card-bg) 65%, transparent); transform: translateY(-2px); }

.lh-sec-head { max-width: 1160px; margin: 0 auto 32px; padding: 0 var(--sp-6); }
.lh-sec-kicker {
  font-size: var(--fs-sm);
  letter-spacing: 2.5px;
  text-transform: uppercase;
  color: var(--lh-copper);
  font-weight: var(--fw-bold);
  margin: 0 0 var(--sp-3);
}
.lh-sec-title {
  font-family: var(--lh-serif);
  font-size: clamp(26px, 3.4vw, 36px);
  font-weight: var(--fw-bold);
  line-height: 1.2;
  margin: 0 0 var(--sp-3);
  letter-spacing: .01em;
}
.lh-sec-desc { color: var(--lh-mute); font-size: var(--fs-base); line-height: 1.8; margin: 0; max-width: 560px; }

/* ═══════════ Hero ═══════════ */
.lh-hero {
  position: relative;
  min-height: min(680px, calc(100vh - 60px));
  display: flex;
  flex-direction: column;
  justify-content: center;
  padding: 88px var(--sp-6) 64px;
}
.lh-hero-inner {
  width: 100%;
  max-width: 1160px;
  margin: 0 auto;
  display: grid;
  grid-template-columns: minmax(0, 1.02fr) minmax(0, .98fr);
  gap: 48px;
  align-items: center;
}
.lh-hero-copy > * { animation: lh-in .8s ease both; }
.lh-hero-copy > *:nth-child(2) { animation-delay: .07s; }
.lh-hero-copy > *:nth-child(3) { animation-delay: .14s; }
.lh-hero-copy > *:nth-child(4) { animation-delay: .2s; }
.lh-hero-copy > *:nth-child(5) { animation-delay: .27s; }
.lh-hero-copy > *:nth-child(6) { animation-delay: .34s; }

.lh-kicker {
  display: flex;
  align-items: center;
  gap: var(--sp-3);
  font-size: var(--fs-sm);
  letter-spacing: 3px;
  text-transform: uppercase;
  color: var(--lh-copper);
  font-weight: var(--fw-bold);
  margin: 0 0 18px;
}
.lh-kicker-rule { width: 44px; height: 1px; background: var(--lh-copper); }
.lh-title {
  font-family: var(--lh-serif);
  font-size: clamp(32px, 4.2vw, 52px);
  font-weight: var(--fw-bold);
  line-height: 1.28;
  letter-spacing: .01em;
  margin: 0 0 16px;
}
.lh-title-line { white-space: nowrap; }
/* 英文标题更长：收字号并允许换行，不被右侧截图卡压住 */
:global(html[lang="en"] .lh-title) { font-size: clamp(28px, 3.2vw, 42px); }
:global(html[lang="en"] .lh-title-line) { white-space: normal; }
.lh-title em { font-style: normal; color: var(--lh-copper); }
.lh-seal {
  display: inline-grid;
  place-items: center;
  width: clamp(28px, 3vw, 40px);
  height: clamp(28px, 3vw, 40px);
  margin-left: .14em;
  font-size: clamp(16px, 1.8vw, 22px);
  font-family: var(--lh-serif);
  font-weight: var(--fw-bold);
  color: var(--on-seal);
  background: var(--lh-seal);
  border-radius: var(--r-xs);
  transform: rotate(-5deg);
  vertical-align: top;
  box-shadow: 0 6px 18px color-mix(in srgb, var(--seal) 35%, transparent);
  letter-spacing: 0;
}
.lh-tagline {
  font-family: var(--lh-serif);
  font-size: clamp(18px, 2.2vw, 22px);
  font-weight: var(--fw-semi);
  line-height: 1.5;
  margin: 0 0 14px;
  max-width: 480px;
}
.lh-desc { color: var(--lh-mute); font-size: var(--fs-base); line-height: 1.8; margin: 0 0 var(--sp-6); max-width: 460px; }
.lh-cta { display: flex; flex-wrap: wrap; gap: var(--sp-3); margin-bottom: 22px; }
.lh-stats {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--sp-3);
  font-size: var(--fs-md);
  color: var(--lh-mute);
  margin: 0;
}
.lh-stats b { color: var(--lh-ink); font-weight: var(--fw-bold); font-variant-numeric: tabular-nums; }
.lh-stats i { width: 3px; height: 3px; border-radius: 50%; background: var(--lh-mute); opacity: .5; }

/* 右：真实截图（浏览器框） */
.lh-hero-art { position: relative; animation: lh-in .9s .2s ease both; }
.lh-shot-frame {
  margin: 0;
  border: 1px solid var(--lh-line);
  border-radius: 18px;
  overflow: hidden;
  background: var(--lh-card);
  box-shadow: var(--shadow-1);
  animation: lh-float 7s ease-in-out infinite;
}
@keyframes lh-float { 0%, 100% { transform: translateY(0); } 50% { transform: translateY(-9px); } }
.lh-shot-bar {
  display: flex;
  align-items: center;
  gap: 7px;
  padding: 11px var(--sp-4);
  background: var(--lh-bg-soft);
  border-bottom: 1px solid var(--lh-line);
  font-size: var(--fs-sm);
  color: var(--lh-mute);
  letter-spacing: .02em;
}
.lh-shot-bar i { width: 10px; height: 10px; border-radius: 50%; background: color-mix(in srgb, var(--brand-1) 28%, transparent); }
.lh-shot-bar i:nth-child(1) { background: color-mix(in srgb, var(--seal) 55%, transparent); }
.lh-shot-bar span { margin-left: 6px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.lh-shot-img { display: block; width: 100%; height: auto; }
.lh-shot-cap {
  padding: var(--sp-3) 18px;
  font-size: 12.5px;
  color: var(--lh-mute);
  border-top: 1px solid var(--lh-line);
  background: var(--lh-card);
}
.lh-chip {
  position: absolute;
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 11px 14px;
  border-radius: 14px;
  background: color-mix(in srgb, var(--card-bg) 94%, transparent);
  border: 1px solid var(--lh-line);
  box-shadow: var(--shadow-1);
  color: var(--lh-copper);
  z-index: 2;
  animation: lh-float 6s .5s ease-in-out infinite;
}
.lh-chip b { display: block; font-size: var(--fs-md); color: var(--lh-ink); }
.lh-chip i { display: block; font-style: normal; font-size: var(--fs-xs); color: var(--lh-mute); margin-top: 2px; }
.lh-chip.c1 { left: -2%; bottom: 12%; }
.lh-chip.c2 { right: -1%; top: 3%; animation-delay: 1.1s; animation-direction: reverse; }

.lh-scroll {
  position: absolute;
  bottom: 26px;
  left: 50%;
  transform: translateX(-50%);
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
  font-size: var(--fs-xs);
  letter-spacing: 3px;
  color: var(--lh-mute);
  margin: 0;
}
.lh-scroll-line { width: 1px; height: 34px; background: var(--lh-copper); opacity: .55; animation: lh-drip 2.2s ease-in-out infinite; transform-origin: top; }
@keyframes lh-drip { 0% { transform: scaleY(.35); } 55% { transform: scaleY(1); } 100% { transform: scaleY(.35); } }

/* ═══════════ 宣言 ═══════════ */
.lh-mani {
  max-width: 920px;
  margin: 0 auto;
  padding: 76px var(--sp-6);
  text-align: center;
}
.lh-mani-label { font-size: var(--fs-xs); letter-spacing: 3px; color: var(--lh-copper); font-weight: var(--fw-bold); margin: 0 0 18px; }
.lh-mani-text {
  font-family: var(--lh-serif);
  font-size: clamp(25px, 3.6vw, 38px);
  font-weight: var(--fw-semi);
  line-height: 1.55;
  margin: 0;
}
.lh-mani-text em { font-style: normal; color: var(--lh-copper); }
.lh-mani-sub { color: var(--lh-mute); font-size: var(--fs-base); line-height: 1.75; margin: 18px 0 0; }

/* ═══════════ 科目图谱：目录式 ═══════════ */
.lh-index, .lh-feats, .lh-recent, .lh-comm { padding: 64px 0; }
.lh-index-groups {
  max-width: 1160px;
  margin: 0 auto;
  padding: 0 var(--sp-6);
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 16px 44px;
}
.lh-group { border-top: 2px solid var(--lh-ink); padding-top: 16px; }
.lh-group-name { font-family: var(--lh-serif); font-size: 19px; font-weight: var(--fw-bold); margin: 0; }
.lh-group-desc { font-size: var(--fs-md); color: var(--lh-mute); line-height: 1.7; margin: var(--sp-2) 0 14px; }
.lh-sub-list { list-style: none; margin: 0; padding: 0; }
.lh-sub-row {
  width: 100%;
  display: grid;
  grid-template-columns: 1fr auto auto 20px;
  align-items: baseline;
  gap: var(--sp-4);
  min-height: 40px; box-sizing: border-box; padding: 10px var(--sp-1);
  border: none;
  border-bottom: 1px solid var(--lh-line);
  background: none;
  cursor: pointer;
  text-align: left;
  font-family: inherit;
}
.lh-sub-name { font-size: var(--fs-lg); font-weight: var(--fw-semi); color: var(--lh-ink); transition: color .2s ease; }
.lh-sub-desc { font-size: var(--fs-md); color: var(--lh-mute); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; max-width: 220px; }
.lh-sub-count {
  font-size: 11.5px;
  font-weight: var(--fw-semi);
  color: var(--lh-copper);
  background: color-mix(in srgb, var(--brand-1) 10%, transparent);
  border: 1px solid color-mix(in srgb, var(--brand-1) 28%, transparent);
  padding: 2px 9px;
  border-radius: 999px;
  white-space: nowrap;
}
.lh-sub-arrow { width: 16px; height: 16px; color: var(--lh-copper); opacity: .45; transition: opacity .2s ease, transform .2s ease; align-self: center; }
.lh-sub-row:hover .lh-sub-name { color: var(--lh-copper); }
.lh-sub-row:hover .lh-sub-arrow { opacity: 1; transform: translateX(3px); }

.lh-group-more { border-top: none; padding-top: 0; }
.lh-more-card {
  width: 100%;
  height: 100%;
  min-height: 180px;
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 10px;
  padding: 22px 20px;
  border: 1px dashed color-mix(in srgb, var(--brand-1) 40%, transparent);
  border-radius: 18px;
  background: var(--lh-bg-soft);
  cursor: pointer;
  text-align: left;
  font-family: inherit;
  color: var(--lh-ink);
  transition: border-color .25s ease, background .25s ease;
}
.lh-more-card:hover { border-color: var(--lh-copper); background: var(--lh-card); }
.lh-more-kicker { font-size: var(--fs-xs); letter-spacing: 2.5px; color: var(--lh-copper); font-weight: var(--fw-bold); }
.lh-more-title { font-family: var(--lh-serif); font-size: var(--fs-xxl); font-weight: var(--fw-bold); }
.lh-more-desc { font-size: 14px; color: var(--lh-mute); line-height: 1.7; }
.lh-more-go { display: inline-flex; align-items: center; gap: 6px; font-size: 14px; font-weight: var(--fw-semi); color: var(--lh-copper); margin-top: auto; }
.lh-more-go :deep(svg) { width: 15px; height: 15px; }

/* ═══════════ 功能一览：编号索引 ═══════════ */
.lh-feat-list {
  max-width: 1160px;
  margin: 0 auto;
  padding: 0 var(--sp-6);
  list-style: none;
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0 48px;
}
.lh-feat {
  display: flex;
  gap: 16px;
  padding: 18px 0;
  border-top: 1px solid var(--lh-line);
}
.lh-feat-no { font-family: var(--lh-serif); font-size: var(--fs-base); font-weight: var(--fw-bold); color: var(--lh-copper); width: 28px; flex: none; padding-top: 5px; }
.lh-feat-ic {
  width: 42px;
  height: 42px;
  flex: none;
  display: grid;
  place-items: center;
  border: 1px solid var(--lh-line);
  border-radius: var(--r-md);
  background: var(--lh-card);
  color: var(--lh-copper);
}
.lh-feat-title { font-size: 17px; font-weight: var(--fw-bold); margin: 0 0 6px; }
.lh-feat-tag {
  font-size: var(--fs-xs);
  font-weight: var(--fw-semi);
  color: var(--lh-copper);
  background: color-mix(in srgb, var(--brand-1) 10%, transparent);
  border: 1px solid color-mix(in srgb, var(--brand-1) 28%, transparent);
  padding: 2px var(--sp-2);
  border-radius: 999px;
  margin-left: var(--sp-2);
  vertical-align: 2px;
  white-space: nowrap;
}
.lh-feat-desc { font-size: 14px; color: var(--lh-mute); line-height: 1.75; margin: 0; }
.lh-feat-cta { display: flex; flex-wrap: wrap; gap: var(--sp-3); justify-content: center; margin-top: 32px; }

/* ═══════════ 最近更新：横线列表 ═══════════ */
.lh-recent-list { max-width: 1160px; margin: 0 auto; padding: 0 var(--sp-6); list-style: none; }
.lh-recent-row {
  display: flex;
  align-items: baseline;
  gap: 14px;
  min-height: 40px; box-sizing: border-box;
  padding: 13px 6px;
  border-top: 1px solid var(--lh-line);
  text-decoration: none;
  color: var(--lh-ink);
}
.lh-recent-list li:last-child .lh-recent-row { border-bottom: 1px solid var(--lh-line); }
.lh-recent-type { font-size: var(--fs-sm); letter-spacing: 1px; color: var(--lh-copper); font-weight: var(--fw-semi); min-width: 72px; }
.lh-recent-title { font-family: var(--lh-serif); font-size: 17px; font-weight: var(--fw-semi); flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; transition: color .2s ease; }
.lh-recent-date { font-size: var(--fs-md); color: var(--lh-mute); font-variant-numeric: tabular-nums; white-space: nowrap; }
.lh-recent-arrow { width: 16px; height: 16px; color: var(--lh-copper); opacity: .4; align-self: center; transition: opacity .2s ease, transform .2s ease; }
.lh-recent-row:hover .lh-recent-title { color: var(--lh-copper); }
.lh-recent-row:hover .lh-recent-arrow { opacity: 1; transform: translateX(3px); }
.lh-empty {
  max-width: 1160px;
  margin: 0 auto;
  padding: 28px var(--sp-6);
  text-align: center;
  color: var(--lh-mute);
  border: 1px dashed var(--lh-line);
  border-radius: 18px;
}

/* ═══════════ 大家在写什么 ═══════════ */
.lh-voices { padding: 64px 0; }
.lh-voice-grid {
  max-width: 1160px;
  margin: 0 auto;
  padding: 0 var(--sp-6);
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: var(--sp-4);
}
.lh-voice-card {
  border: 1px solid var(--lh-line);
  border-radius: 18px;
  background: var(--lh-card);
  transition: transform .2s ease, border-color .2s ease, box-shadow .2s ease;
}
.lh-voice-card:hover { transform: translateY(-3px); border-color: color-mix(in srgb, var(--brand-1) 45%, transparent); box-shadow: var(--shadow-1); }
.lh-voice-link { display: block; padding: 18px 18px 14px; text-decoration: none; color: var(--lh-ink); }
.lh-voice-top { display: flex; justify-content: space-between; align-items: center; gap: 10px; margin: 0 0 var(--sp-3); }
.lh-voice-type {
  font-size: 11.5px;
  font-weight: var(--fw-bold);
  letter-spacing: 1px;
  color: var(--lh-copper);
  background: color-mix(in srgb, var(--brand-1) 10%, transparent);
  border: 1px solid color-mix(in srgb, var(--brand-1) 28%, transparent);
  padding: 2px 9px;
  border-radius: 999px;
  white-space: nowrap;
}
.lh-voice-date { font-size: var(--fs-sm); color: var(--lh-mute); font-variant-numeric: tabular-nums; white-space: nowrap; }
.lh-voice-title {
  font-family: var(--lh-serif);
  font-size: 17px;
  font-weight: var(--fw-bold);
  line-height: 1.45;
  margin: 0 0 10px;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  min-height: 2.9em;
}
.lh-voice-meta { display: flex; align-items: center; gap: 14px; margin: 0; font-size: var(--fs-md); color: var(--lh-mute); }
.lh-voice-author { font-weight: var(--fw-semi); color: var(--lh-ink2); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; max-width: 150px; }
.lh-voice-num { display: inline-flex; align-items: center; gap: var(--sp-1); font-variant-numeric: tabular-nums; white-space: nowrap; }
.lh-voice-num :deep(svg) { width: 14px; height: 14px; color: var(--lh-copper); }

/* ═══════════ 社区数据 ═══════════ */
.lh-comm { max-width: 1160px; margin: 0 auto; padding-left: var(--sp-6); padding-right: var(--sp-6); }
.lh-comm-text { color: var(--lh-mute); font-size: var(--fs-base); line-height: 1.75; margin: 0 0 22px; max-width: 560px; }
.lh-comm-stats { display: grid; grid-template-columns: repeat(5, 1fr); gap: 14px; }
.lh-comm-stat {
  padding: 18px 10px;
  border: 1px solid var(--lh-line);
  border-radius: 18px;
  background: var(--lh-card);
  text-align: center;
  transition: transform .2s ease, border-color .2s ease;
}
.lh-comm-stat:hover { transform: translateY(-3px); border-color: color-mix(in srgb, var(--brand-1) 45%, transparent); }
.lh-comm-stat b { display: block; font-family: var(--lh-serif); font-size: 28px; font-weight: var(--fw-bold); line-height: 1; font-variant-numeric: tabular-nums; }
.lh-comm-stat span { display: block; font-size: 12.5px; color: var(--lh-mute); margin-top: var(--sp-2); }

/* ═══════════ 下载：深色版块 ═══════════ */
.lh-dl { padding: 64px var(--sp-6) 72px; }
.lh-dl-inner {
  max-width: 1160px;
  margin: 0 auto;
  background: var(--lh-dark);
  color: var(--home-panel-text);
  border-radius: var(--r-panel);
  padding: 44px 40px;
  display: grid;
  grid-template-columns: 300px 1fr;
  gap: 36px;
  align-items: start;
}
.lh-dl .lh-sec-kicker { color: var(--lh-gold); }
.lh-dl .lh-sec-title { color: var(--home-panel-text); }
.lh-dl .lh-sec-desc { color: color-mix(in srgb, var(--home-panel-text) 72%, transparent); }
.lh-dl-guide {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  margin-top: 16px;
  font-size: 14px;
  font-weight: var(--fw-semi);
  color: var(--lh-gold);
  text-decoration: none;
  border-bottom: 1px solid color-mix(in srgb, var(--brand-3) 50%, transparent);
  padding-bottom: 3px;
}
.lh-dl-guide :deep(svg) { width: 15px; height: 15px; }
.lh-dl-cards { display: grid; grid-template-columns: repeat(3, 1fr); gap: var(--sp-4); }
.lh-dl-card {
  position: relative;
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  padding: 20px 18px;
  border: 1px solid color-mix(in srgb, var(--home-panel-text) 18%, transparent);
  border-radius: 18px;
}
/* 按设备推荐的那一项：铜棕描边 + “推荐”小徽标 */
.lh-dl-card.is-recommended { border-color: var(--lh-copper2); box-shadow: 0 0 0 1px var(--lh-copper2); }
.lh-dl-reco {
  position: absolute;
  top: -10px;
  right: 12px;
  background: var(--lh-copper2);
  color: var(--btn-text-contrast);
  font-size: var(--fs-xs);
  font-weight: var(--fw-bold);
  line-height: 1;
  padding: var(--sp-1) 9px;
  border-radius: 999px;
  white-space: nowrap;
}
.lh-dl-ic {
  width: 42px;
  height: 42px;
  display: grid;
  place-items: center;
  border: 1px solid color-mix(in srgb, var(--home-panel-text) 25%, transparent);
  border-radius: var(--r-md);
  color: var(--lh-gold);
  margin-bottom: var(--sp-3);
}
.lh-dl-card h3 { font-size: 18px; font-weight: var(--fw-bold); margin: 0 0 6px; color: var(--home-panel-text); }
.lh-dl-card p { font-size: 13.5px; line-height: 1.7; color: color-mix(in srgb, var(--home-panel-text) 65%, transparent); margin: 0 0 20px; flex: 1; }
.lh-dl-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-height: 44px; box-sizing: border-box;
  padding: 10px 20px;
  border-radius: 999px;
  background: var(--lh-copper2);
  color: var(--btn-text-contrast);
  font-size: 14px;
  font-weight: var(--fw-bold);
  text-decoration: none;
  transition: background .2s ease, transform .2s ease;
}
.lh-dl-btn:hover { background: var(--lh-gold); transform: translateY(-2px); }
.lh-dl-link {
  margin-top: var(--sp-3);
  font-size: var(--fs-md);
  color: color-mix(in srgb, var(--home-panel-text) 70%, transparent);
  text-decoration: underline;
  text-underline-offset: 3px;
}
.lh-dl-link:hover { color: var(--home-panel-text); }

/* ═══════════ 页脚 ═══════════ */
.lh-footer { max-width: 1160px; margin: 0 auto; padding: 0 var(--sp-6) 36px; }
.lh-foot-main {
  display: flex;
  justify-content: space-between;
  gap: 28px;
  flex-wrap: wrap;
  border-top: 1px solid var(--lh-line);
  padding-top: 24px;
}
.lh-foot-name { font-size: var(--fs-lg); font-weight: var(--fw-bold); margin: 0; display: flex; align-items: center; }
.lh-seal-xs {
  display: inline-grid;
  place-items: center;
  width: 22px;
  height: 22px;
  margin-right: var(--sp-2);
  font-family: var(--lh-serif);
  font-size: var(--fs-md);
  font-weight: var(--fw-bold);
  color: var(--on-seal);
  background: var(--lh-seal);
  border-radius: 3px;
  transform: rotate(-4deg);
}
.lh-foot-slogan { color: var(--lh-mute); font-size: var(--fs-md); line-height: 1.7; margin: var(--sp-3) 0 var(--sp-2); max-width: 340px; }
.lh-foot-mail { color: var(--lh-mute); font-size: var(--fs-md); margin: 0; }
.lh-foot-mail a { color: var(--lh-copper); text-decoration: none; }
.lh-foot-mail a:hover { text-decoration: underline; }
.lh-foot-links { display: flex; gap: 8px 18px; flex-wrap: wrap; align-content: flex-start; }
.lh-foot-link { display: inline-flex; align-items: center; min-height: 40px; font-size: 13.5px; color: var(--lh-mute); text-decoration: none; transition: color .2s ease; }
.lh-foot-link:hover { color: var(--lh-copper); }
.lh-foot-copy { text-align: center; color: var(--lh-mute); font-size: var(--fs-sm); margin-top: 24px; }
.lh-foot-beian { display: flex; justify-content: center; gap: 20px; margin-top: 10px; padding-top: 10px; border-top: 1px solid var(--lh-line); }
.lh-beian-link { color: var(--lh-mute); font-size: var(--fs-sm); text-decoration: none; display: inline-flex; align-items: center; gap: var(--sp-1); }
.lh-beian-link:hover { color: var(--lh-ink); }
.lh-beian-icon { height: 16px; width: auto; display: block; flex-shrink: 0; }

/* ═══════════ 响应式 ═══════════ */
@media (max-width: 1024px) {
  .lh-hero-inner { grid-template-columns: 1fr; gap: 40px; }
  .lh-hero { min-height: 0; padding-top: 80px; }
  .lh-hero-art { min-height: 0; }
  .lh-dl-inner { grid-template-columns: 1fr; gap: 28px; padding: 36px 28px; }
  .lh-feat-list { grid-template-columns: 1fr; gap: 0; }
}
@media (max-width: 720px) {
  .lh-hero { padding: 56px 20px 44px; }
  .lh-title { font-size: clamp(29px, 8.4vw, 36px); }
  .lh-tagline { font-size: 17px; }
  .lh-desc { font-size: 14px; }
  .lh-btn { padding: var(--sp-3) 20px; font-size: 14px; }
  .lh-scroll { display: none; }
  .lh-mani { padding: 56px 20px; }
  .lh-index, .lh-feats, .lh-recent, .lh-voices, .lh-comm { padding: 48px 0; }
  .lh-voice-grid { grid-template-columns: 1fr; }
  .lh-index-groups { grid-template-columns: 1fr; gap: 28px; }
  .lh-sub-row { grid-template-columns: 1fr auto 18px; gap: var(--sp-3); }
  .lh-sub-desc { display: none; }
  .lh-feat { padding: 16px 0; }
  .lh-feat-no { width: 22px; }
  .lh-recent-type { display: none; }
  .lh-recent-title { font-size: 17px; }
  .lh-recent-date { font-size: var(--fs-sm); }
  .lh-comm-stats { grid-template-columns: repeat(2, 1fr); }
  .lh-comm-stat:last-child { grid-column: span 2; }
  .lh-dl { padding: 48px var(--sp-4) 56px; }
  .lh-dl-inner { padding: 28px 20px; border-radius: 22px; }
  /* 移动端下载区：三项横向铺开（3 列紧凑卡片），不再竖着叠满一页；
     每项只留图标 + 名字 + 按钮，描述和绿色免安装链接收起，推荐项仍有徽标 */
  .lh-dl-cards { grid-template-columns: repeat(3, 1fr); gap: 10px; }
  .lh-dl-card { padding: 14px 10px var(--sp-3); align-items: center; text-align: center; }
  .lh-dl-ic { width: 36px; height: 36px; margin-bottom: 10px; }
  .lh-dl-card h3 { font-size: 14.5px; margin-bottom: var(--sp-3); }
  .lh-dl-card p { display: none; }
  .lh-dl-btn { padding: 9px 10px; font-size: 12.5px; width: 100%; }
  .lh-dl-link { display: none; }
  .lh-dl-reco { top: -9px; right: 8px; font-size: 10px; padding: 3px 7px; }
  .lh-chip { display: none; }
  .lh-hero-art { padding-bottom: var(--sp-2); }
  .lh-foot-main { flex-direction: column; gap: var(--sp-6); }
}
@media (prefers-reduced-motion: reduce) {
  .reveal { opacity: 1; transform: none; transition: none; }
  .lh-shot-frame, .lh-chip, .lh-scroll-line { animation: none; }
  .lh-hero-copy > * { animation: none; }
}
</style>
