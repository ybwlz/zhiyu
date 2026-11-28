<template>
  <div class="kb-home" :data-theme="themeState.id">
    <!-- 鼠标跟随光晕 -->
    <div class="mouse-glow" :style="mouseGlowStyle"></div>


    <div class="kb-content">

      <main class="kb-main">
        <!-- ═══════ Hero：左文案 + 右悬浮界面（背景仍走三套主题） ═══════ -->
        <section class="kb-hero" id="top">
          <div class="hero-grid">
            <div class="hero-copy">
              <p class="hero-badge">{{ site.kicker }}</p>
              <h1 class="hero-title">
                {{ site.name }}
                <span class="hero-title-accent">个人知识库</span>
              </h1>
              <p class="hero-tagline">{{ site.tagline }}</p>
              <p class="hero-desc">{{ site.desc }}</p>

              <div v-if="auth.isLogin && today" class="today-strip">
                <span class="ts-item">⏱ 今日阅读 <b>{{ today.today_read_min }}</b> 分钟</span>
                <span class="ts-item">🤖 AI <b>{{ today.ai_used }}</b>/{{ today.ai_quota }}</span>
                <span class="ts-item">🪙 <b>{{ today.points }}</b></span>
                <router-link to="/zhiyu/mall" class="ts-link">商城</router-link>
              </div>

              <div class="hero-cta">
                <template v-if="auth.isLogin">
                  <router-link to="/zhiyu/learn" class="btn-hero primary">进入知识库</router-link>
                  <router-link to="/download" class="btn-hero">下载客户端</router-link>
                </template>
                <template v-else>
                  <router-link to="/login" class="btn-hero primary">打开网页版</router-link>
                  <router-link to="/download" class="btn-hero">下载客户端</router-link>
                </template>
              </div>

              <div class="hero-stats-inline">
                <span><b>{{ stats.docs }}</b> 篇笔记</span>
                <i></i>
                <span><b>{{ stats.subjects }}</b> 个科目</span>
                <i></i>
                <span><b>{{ stats.days }}</b> 天积累</span>
              </div>
            </div>

            <div class="hero-visual" aria-hidden="true">
              <div class="hero-glow"></div>
              <div class="hero-shot">
                <img src="/shots/app-notes.png?v=3" alt="" loading="eager" />
              </div>
              <div class="hero-float f1">
                <span>📝</span>
                <div><b>Markdown</b><i>公式 · 代码 · 批注</i></div>
              </div>
              <div class="hero-float f2">
                <span>🤖</span>
                <div><b>AI 助手</b><i>基于你的笔记作答</i></div>
              </div>
            </div>
          </div>
        </section>

        <!-- 移动端专属：最近更新跑马灯（hero 下方独立延伸，不挤上方文字） -->
        <div class="recent-mobile">
          <RecentMarquee v-if="!loading && recentDocs.length > 0" :docs="recentDocs" />
        </div>

        <!-- ═══════ 精选笔记轮播 ═══════ -->
        <SpotlightCarousel :docs="recentDocs" />

        <!-- ═══════ 科目横移区（桌面下滑漫游 / 移动端横向拖拽） ═══════ -->
        <section ref="subjectsWrapRef" class="kb-subjects">
          <div class="subjects-sticky">
            <div class="subjects-layout">
              <div class="subjects-copy">
                <p class="section-kicker">SUBJECTS</p>
                <h2 class="section-title">科目<span class="grad">图谱</span></h2>
                <p class="section-desc">按科目组织你的知识版图，左右拖动横向漫游。</p>
                <div class="subjects-progress">
                  <div class="progress-fill" :style="{ width: (subjectsProgress * 100) + '%' }"></div>
                </div>
                <p class="subjects-hint">{{ isTouchDevice ? '← 左右滑动探索' : '↓ 滚动开始横向探索' }}</p>
              </div>

              <div class="subjects-viewport" @scroll="updateSubjectsProgress">
                <div ref="subjectsTrackRef" class="subjects-track" :style="{ transform: `translate3d(${subjectsTranslate}px,0,0)` }">
                  <template v-for="group in subjects" :key="group.group">
                    <div class="subject-card" v-for="card in group.cards" :key="card.name" :style="{ '--accent': card.accent }" @click="goSubject(card.name)">
                      <div class="subject-card-head">
                        <span class="subject-emoji">{{ card.emoji }}</span>
                        <span class="subject-group">{{ group.group }}</span>
                        <span v-if="subjectCount(card.name) > 0" class="subject-count">{{ subjectCount(card.name) }} 篇</span>
                      </div>
                      <h3 class="subject-name">{{ card.name }}</h3>
                      <p class="subject-desc">{{ card.desc }}</p>
                      <div class="subject-foot">
                        <span class="subject-go">进入科目 →</span>
                      </div>
                      <span class="subject-shine"></span>
                    </div>
                  </template>

                  <div class="subject-card subject-more" @click="router.push('/zhiyu/docs')">
                    <div class="subject-emoji">🧭</div>
                    <h3 class="subject-name">全部文档</h3>
                    <p class="subject-desc">浏览知识库中的所有笔记，按分类快速定位。</p>
                    <div class="subject-foot"><span class="subject-go">前往阅览室 →</span></div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </section>

        <!-- ═══════ 功能特性（纯官网展示：不跳应用、不逼登录） ═══════ -->
        <section id="features" class="kb-features">
          <div class="container">
            <p class="section-kicker">CAPABILITIES</p>
            <h2 class="section-title">功能<span class="grad">一览</span></h2>
            <p class="section-desc">精选核心能力；完整介绍与产品实拍见「功能」页。</p>

            <div class="feature-grid">
              <article class="feature-card" v-for="feat in highlightFeatures" :key="feat.title">
                <div class="feature-icon">{{ feat.icon }}</div>
                <div class="feature-title-row">
                  <h3 class="feature-title">{{ feat.title }}</h3>
                  <span class="feature-tag">{{ feat.tag }}</span>
                </div>
                <p class="feature-desc">{{ feat.desc }}</p>
              </article>
            </div>

            <div class="feature-cta">
              <router-link to="/features" class="feature-cta-btn">查看全部功能</router-link>
              <router-link to="/download" class="feature-cta-btn ghost">下载客户端</router-link>
            </div>
          </div>
        </section>

        <!-- ═══════ 社区数据（匿名统计，不公开个人行为） ═══════ -->
        <section class="kb-feed">
          <div class="container">
            <p class="section-kicker">COMMUNITY</p>
            <h2 class="section-title">社区<span class="grad">数据</span></h2>
            <p class="section-desc">知屿正在生长的足迹——只统计总量，不公开任何个人行为。</p>

            <div class="feed-stats">
              <div class="feed-stat">
                <b>{{ communityStats.notes }}</b><span>篇笔记</span>
              </div>
              <div class="feed-stat">
                <b>{{ communityStats.likes }}</b><span>次点赞</span>
              </div>
              <div class="feed-stat">
                <b>{{ communityStats.favorites }}</b><span>次收藏</span>
              </div>
              <div class="feed-stat">
                <b>{{ communityStats.comments }}</b><span>条评论</span>
              </div>
              <div class="feed-stat">
                <b>{{ communityStats.downloads }}</b><span>次下载</span>
              </div>
            </div>
          </div>
        </section>

        <!-- ═══════ 最近更新（移动端已上移到 hero，此处仅桌面显示） ═══════ -->
        <section class="kb-recent desktop-only">
          <div class="container">
            <p class="section-kicker">RECENT</p>
            <h2 class="section-title">最近<span class="grad">更新</span></h2>
            <p class="section-desc">知识库最新收录与修订的笔记。</p>

            <div v-if="loading" class="recent-empty">加载中…</div>
            <div v-else-if="recentDocs.length === 0" class="recent-empty">还没有笔记公开内容</div>
            <RecentMarquee v-else :docs="recentDocs" />
          </div>
        </section>

        <!-- ═══════ 底部 ═══════ -->
        <footer class="kb-footer">
          <div class="footer-main">
            <div class="footer-brand-col">
              <div class="footer-brand">✦ {{ site.fullName }}</div>
              <p class="footer-slogan">把散落的笔记、截图与灵感，汇成一座属于自己的知识岛</p>
            </div>
            <div class="footer-links-col">
              <router-link to="/terms" class="footer-link">服务条款</router-link>
              <router-link to="/privacy" class="footer-link">隐私协议</router-link>
              <router-link to="/guide" class="footer-link">使用引导</router-link>
              <router-link to="/changelog" class="footer-link">更新日志</router-link>
              <router-link to="/download" class="footer-link">下载客户端</router-link>
              <router-link to="/#contact" class="footer-link">联系我们</router-link>
            </div>
          </div>
          <div class="footer-copy">© 2026 知屿 · 保留所有权利</div>
          <div v-if="siteConfig.icp_no || siteConfig.gongan_no" class="footer-beian">
            <a v-if="siteConfig.icp_no" class="beian-link" :href="siteConfig.icp_link || 'https://beian.miit.gov.cn/'" target="_blank" rel="noopener">{{ siteConfig.icp_no }}</a>
            <a v-if="siteConfig.gongan_no" class="beian-link" :href="gonganHref" target="_blank" rel="noopener">
              <img class="beian-icon" :src="gonganIcon" alt="公安备案" />{{ siteConfig.gongan_no }}
            </a>
          </div>
        </footer>
      </main>
    </div>

    <!-- AI 助手浮窗 -->

  </div>
</template>
<script setup>
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { useRouter } from 'vue-router'
import { kbConfig } from '@/constants/homeConfig.js'
import { themeState } from '@/design/theme.js'
import { useFileListStore } from '@/stores/fileList.js'
import { storeToRefs } from 'pinia'


import SpotlightCarousel from '@/components/SpotlightCarousel.vue'
import RecentMarquee from '@/components/RecentMarquee.vue'

const router = useRouter()
const { site, subjects, features } = kbConfig
// 首页只展示精选 4 项，完整功能与截图在 /features
const highlightFeatures = computed(() => features.slice(0, 4))



// ── 鼠标跟随光晕 ───────────────────────────────────────────
const mouse = ref({ x: -400, y: -400 })
const mouseGlowStyle = computed(() => ({ transform: `translate3d(${mouse.value.x}px, ${mouse.value.y}px, 0)` }))
const onMouseMove = (e) => {
  mouse.value.x = e.clientX
  mouse.value.y = e.clientY
}

// ── 数据 ───────────────────────────────────────────────────
const store = useFileListStore()
const { fileListData, typesData, loading } = storeToRefs(store)

// ── 科目笔记数 ──
const subjectCount = (name) => {
  if (!Array.isArray(fileListData.value)) return 0
  return fileListData.value.filter(d => d.type === name).length
}
// ── 登录用户今日概览（仅本人可见自己的数据） ──
import api from '@/utils/api.js'
import { useAuthStore } from '@/stores/auth.js'
const auth = useAuthStore()
const today = ref(null)
const loadToday = async () => {
  if (!auth.isLogin) return
  try {
    const res = await api.get('/user/today')
    today.value = res.data
  } catch (e) { /* 忽略 */ }
}
// ── 社区数据（匿名聚合统计，不暴露个人行为） ──
const communityStats = computed(() => {
  const all = Array.isArray(fileListData.value) ? fileListData.value : []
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
// 公安备案：图标随项目打包（官方图标本地化，不依赖外链，断网/桌面版/手机版都能显示），
// 站长在管理后台只需填备案号，图标与链接自动带上。
const gonganIcon = import.meta.env.BASE_URL + 'gongan-beian.png'
// 链接优先级：后台填的「公安链接」> 用备案号按官方规则自动拼 > 官方查询首页
const gonganHref = computed(() => {
  if (siteConfig.value.gongan_link) return siteConfig.value.gongan_link
  const code = String(siteConfig.value.gongan_no || '').replace(/\D/g, '')
  return code
    ? `https://beian.mps.gov.cn/#/query/webSearch?code=${code}`
    : 'https://beian.mps.gov.cn/'
})

onMounted(() => {
  store.fetchDocs()
  loadToday()
  loadSiteConfig()
  // 科目图谱：PC = 下滑驱动横移；平板/手机 = 原生横向滚动（进度条由模板 @scroll 更新）
  window.addEventListener('scroll', onScroll, { passive: true })
  window.addEventListener('mousemove', onMouseMove, { passive: true })
  onScroll()
  updateSubjectsProgress()
})
onUnmounted(() => {
  window.removeEventListener('scroll', onScroll)
  window.removeEventListener('mousemove', onMouseMove)
})

// ── 统计（数字滚动） ───────────────────────────────────────
const stats = computed(() => {
  const docs = Array.isArray(fileListData.value) ? fileListData.value : []
  const types = Array.isArray(typesData.value) ? typesData.value : []
  const subjCount = subjects.reduce((n, g) => n + g.cards.length, 0)
  // 知识库已积累天数：取最早一篇文档创建时间算起
  let days = 1
  if (docs.length > 0) {
    const dates = docs.map((d) => d.created_at || d.updated_at).filter(Boolean).map((s) => new Date(s.replace(' ', 'T')).getTime()).filter(Number.isFinite)
    if (dates.length > 0) {
      days = Math.max(1, Math.floor((Date.now() - Math.min(...dates)) / 86400000))
    }
  }
  return { docs: docs.length, subjects: subjCount, types: types.length, days }
})

// ── 最近更新 ───────────────────────────────────────────────
const recentDocs = computed(() => {
  const docs = Array.isArray(fileListData.value) ? [...fileListData.value] : []
  return docs
    .sort((a, b) => (b.updated_at || b.created_at || '').localeCompare(a.updated_at || a.created_at || ''))
    .slice(0, 12)
})

const fmtDate = (s) => (s || '').slice(0, 10)

// ── 跳转 ───────────────────────────────────────────────────
const goSubject = (name) => router.push({ path: '/zhiyu/notes', query: { type: name } })
const goDoc = (doc) => router.push(`/zhiyu/docs/${doc.public_id}`)

// ── 科目横向漫游 ─────────────────────────────────────────
// PC(鼠标)：下滑仅横移 —— 280vh sticky，页面滚动驱动图谱横向平移（恢复原行为）
// 平板/手机(触摸)：普通区块 —— 下滑正常滚动跳过图谱区，图谱区左右滑动探索（原生横向滚动）
const subjectsWrapRef = ref(null)
const subjectsTrackRef = ref(null)
const subjectsTranslate = ref(0)
const subjectsProgress = ref(0)
const isTouchDevice = window.matchMedia('(pointer: coarse)').matches

const applySubjectsX = (x) => {
  const wrap = subjectsWrapRef.value
  const track = subjectsTrackRef.value
  if (!wrap || !track) return
  const viewport = wrap.querySelector('.subjects-viewport')
  if (!viewport) return
  const maxX = Math.max(0, track.scrollWidth - viewport.clientWidth)
  const v = Math.min(0, Math.max(-maxX, x))
  subjectsTranslate.value = v
  subjectsProgress.value = maxX > 0 ? -v / maxX : 0
}

// PC：页面滚动驱动横移（触摸设备不劫持滚动——下滑直接滑过图谱区，图谱靠左右滑动探索）
const onScroll = () => {
  if (isTouchDevice) return
  const wrap = subjectsWrapRef.value
  if (!wrap) return
  const total = wrap.offsetHeight - window.innerHeight
  if (total <= 0) return
  const p = Math.min(1, Math.max(0, -wrap.getBoundingClientRect().top / total))
  applySubjectsX(-p * (() => {
    const track = subjectsTrackRef.value
    const viewport = wrap.querySelector('.subjects-viewport')
    return track && viewport ? Math.max(0, track.scrollWidth - viewport.clientWidth) : 0
  })())
}

// 平板/手机：普通区块，原生横向滚动，进度条跟随容器滚动位置
const updateSubjectsProgress = () => {
  const vp = subjectsWrapRef.value?.querySelector('.subjects-viewport')
  if (!vp) return
  const max = vp.scrollWidth - vp.clientWidth
  if (max > 0) subjectsProgress.value = vp.scrollLeft / max
}
</script>
<style scoped>
.kb-home {
  position: relative;
  min-height: 100vh;
  color: var(--text1);
  overflow-x: clip; /* 裁切横向溢出但【不创建滚动容器】：overflow-x:hidden 会破坏内部 sticky（下滑横移失效），clip 不会 */
  transition: color .4s ease, background .4s ease;
}
.kb-content {
  position: relative;
  z-index: 1;
}

/* 主题背景淡入淡出 */
.bg-fade-enter-active, .bg-fade-leave-active { transition: opacity 0.45s ease; }
.bg-fade-enter-from, .bg-fade-leave-to { opacity: 0; }

/* 鼠标跟随光晕：即时跟手（无长过渡），位于内容之上、导航之下 */
.mouse-glow {
  position: fixed;
  top: 0;
  left: 0;
  width: 340px;
  height: 340px;
  margin: -170px 0 0 -170px;
  border-radius: 50%;
  pointer-events: none;
  z-index: 40;
  background: radial-gradient(circle, color-mix(in srgb, var(--brand-1) 18%, transparent) 0%, color-mix(in srgb, var(--brand-2) 9%, transparent) 45%, transparent 68%);
  filter: blur(14px);
  opacity: 0.9;
  transform: translate3d(0, 0, 0);
  will-change: transform;
}

/* ═══════════ 导航栏 ═══════════ */
.kb-nav {
  position: fixed;
  top: 0;
  left: 0;
  right: 0;
  z-index: 100;
  backdrop-filter: blur(14px);
  -webkit-backdrop-filter: blur(14px);
  background: color-mix(in srgb, var(--bg) 55%, transparent);
  border-bottom: 1px solid transparent;
  transition: border-color .3s ease, background .3s ease;
}
.kb-nav.scrolled {
  border-bottom-color: var(--border);
  background: color-mix(in srgb, var(--bg) 82%, transparent);
}
.nav-inner {
  max-width: var(--layout-max-width);
  margin: 0 auto;
  padding: 0 var(--layout-padding);
  height: 60px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
}
.nav-brand {
  display: flex;
  align-items: center;
  gap: 8px;
  text-decoration: none;
  color: var(--text1);
  font-weight: 700;
  font-size: 17px;
}
.brand-mark {
  width: 30px;
  height: 30px;
  border-radius: 10px;
  background: linear-gradient(135deg, var(--brand-1), var(--brand-2));
  color: #fff;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 16px;
  box-shadow: 0 4px 14px color-mix(in srgb, var(--brand-1) 45%, transparent);
}
.nav-links { display: flex; gap: 22px; }
.nav-link {
  font-size: 14px;
  font-weight: 500;
  color: var(--text2);
  text-decoration: none;
  transition: color .2s;
  position: relative;
  padding: 4px 0;
}
.nav-link:hover, .nav-link.active { color: var(--text1); }
.nav-link.active::after {
  content: '';
  position: absolute;
  left: 0;
  right: 0;
  bottom: -2px;
  height: 2px;
  border-radius: 2px;
  background: linear-gradient(90deg, var(--brand-1), var(--brand-2));
}

.theme-switcher {
  display: flex;
  gap: 6px;
  padding: 4px;
  border-radius: 999px;
  background: var(--btn-bg);
  border: 1px solid var(--border);
}
.theme-opt {
  display: flex;
  align-items: center;
  gap: 5px;
  border: none;
  background: transparent;
  color: var(--text2);
  padding: 6px 12px;
  border-radius: 999px;
  cursor: pointer;
  font-size: 13px;
  transition: all .2s;
}
.theme-opt:hover { color: var(--text1); }
.theme-opt.active {
  background: var(--card-bg);
  color: var(--text1);
  box-shadow: 0 2px 10px color-mix(in srgb, var(--brand-1) 25%, transparent);
  border: 1px solid var(--border);
  padding: 5px 11px;
}
.theme-icon { font-size: 14px; line-height: 1; }
.theme-label { font-weight: 500; }

/* ═══════════ Hero ═══════════ */
.kb-hero {
  min-height: calc(100vh - 72px);
  display: flex;
  align-items: center;
  padding: 88px 24px 48px;
}
.hero-grid {
  width: 100%;
  max-width: 1120px;
  margin: 0 auto;
  display: grid;
  grid-template-columns: minmax(0, 1.05fr) minmax(0, 1fr);
  gap: 48px;
  align-items: center;
}
.hero-copy { min-width: 0; }
.hero-badge {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  font-size: 11px;
  letter-spacing: 2.5px;
  text-transform: uppercase;
  color: var(--brand-1);
  font-weight: 700;
  margin: 0 0 18px;
  padding: 6px 12px;
  border-radius: 999px;
  border: 1px solid color-mix(in srgb, var(--brand-1) 35%, transparent);
  background: color-mix(in srgb, var(--brand-1) 10%, transparent);
  animation: hero-in .7s ease both;
}
.hero-title {
  font-size: clamp(42px, 6.2vw, 68px);
  font-weight: 800;
  line-height: 1.08;
  letter-spacing: -0.03em;
  margin: 0 0 8px;
  color: var(--text1);
  animation: hero-in .7s .08s ease both;
}
.hero-title-accent {
  display: block;
  background: var(--kb-grad);
  background-size: 260% 100%;
  -webkit-background-clip: text;
  background-clip: text;
  color: transparent;
  animation: grad-flow 10s ease-in-out infinite alternate;
}
.hero-tagline {
  font-size: clamp(17px, 2.2vw, 21px);
  color: var(--text1);
  font-weight: 600;
  margin: 12px 0 10px;
  animation: hero-in .7s .14s ease both;
}
.hero-desc {
  color: var(--text2);
  font-size: 15px;
  line-height: 1.75;
  margin: 0 0 28px;
  max-width: 440px;
  animation: hero-in .7s .2s ease both;
}

.hero-cta {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  margin-bottom: 22px;
  animation: hero-in .7s .28s ease both;
}
.btn-hero {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  padding: 13px 26px;
  border-radius: 999px;
  font-size: 15px;
  font-weight: 700;
  text-decoration: none;
  color: var(--text1);
  border: 1px solid var(--border);
  background: color-mix(in srgb, var(--card-bg) 80%, transparent);
  backdrop-filter: blur(8px);
  transition: transform .22s, box-shadow .22s, border-color .22s;
  position: relative;
  overflow: hidden;
}
.btn-hero.primary {
  color: #fff;
  border-color: transparent;
  background: linear-gradient(135deg, var(--brand-1), var(--brand-2));
  box-shadow: 0 10px 28px color-mix(in srgb, var(--brand-1) 35%, transparent);
}
.btn-hero.primary::after {
  content: '';
  position: absolute;
  inset: 0;
  background: linear-gradient(110deg, transparent 30%, rgba(255,255,255,.28) 50%, transparent 70%);
  transform: translateX(-120%);
  transition: transform .55s ease;
}
.btn-hero.primary:hover::after { transform: translateX(120%); }
.btn-hero:hover {
  transform: translateY(-2px);
  border-color: color-mix(in srgb, var(--brand-1) 45%, var(--border));
}
.btn-hero.primary:hover {
  box-shadow: 0 14px 34px color-mix(in srgb, var(--brand-1) 45%, transparent);
}

.today-strip {
  display: flex; flex-wrap: wrap; align-items: center; gap: 14px;
  margin: 0 0 18px; padding: 10px 16px;
  width: fit-content; max-width: 100%;
  border-radius: 999px;
  background: var(--bg-soft);
  border: 1px solid var(--border);
  font-size: 12.5px; color: var(--text2);
  animation: hero-in .7s .22s ease both;
}
.ts-item b { color: var(--brand-1); font-size: 13px; }
.ts-link {
  color: #fff; text-decoration: none;
  background: linear-gradient(120deg, var(--brand-1), var(--brand-2));
  padding: 4px 12px; border-radius: 999px; font-size: 12px; font-weight: 600;
}

.hero-stats-inline {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
  font-size: 13px;
  color: var(--text2);
  animation: hero-in .7s .36s ease both;
}
.hero-stats-inline b {
  color: var(--text1);
  font-weight: 700;
  font-variant-numeric: tabular-nums;
}
.hero-stats-inline i {
  width: 3px; height: 3px; border-radius: 50%;
  background: var(--text2); opacity: .45;
}

/* 右侧悬浮界面 */
.hero-visual {
  position: relative;
  min-height: 360px;
  animation: hero-in .85s .18s ease both;
}
.hero-glow {
  position: absolute;
  width: 78%;
  height: 70%;
  left: 12%;
  top: 12%;
  border-radius: 50%;
  background: radial-gradient(circle, color-mix(in srgb, var(--brand-1) 28%, transparent), transparent 68%);
  filter: blur(28px);
  pointer-events: none;
}
.hero-shot {
  position: relative;
  border-radius: 18px;
  overflow: hidden;
  border: 1px solid color-mix(in srgb, var(--brand-1) 25%, var(--border));
  background: var(--card-bg);
  box-shadow:
    0 30px 80px rgba(0, 0, 0, .22),
    0 0 0 1px color-mix(in srgb, #fff 6%, transparent) inset;
  transform: perspective(1200px) rotateY(-8deg) rotateX(4deg) rotate(1.5deg);
  animation: shot-float 7s ease-in-out infinite;
}
.hero-shot img {
  display: block;
  width: 100%;
  height: auto;
  vertical-align: middle;
}
.hero-float {
  position: absolute;
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 12px 14px;
  border-radius: 14px;
  background: color-mix(in srgb, var(--card-bg) 88%, transparent);
  border: 1px solid var(--border);
  backdrop-filter: blur(12px);
  box-shadow: 0 12px 32px rgba(0, 0, 0, .14);
  z-index: 2;
}
.hero-float span { font-size: 22px; line-height: 1; }
.hero-float b { display: block; font-size: 13px; color: var(--text1); }
.hero-float i {
  display: block; font-style: normal; font-size: 11px;
  color: var(--text2); margin-top: 2px;
}
.hero-float.f1 {
  left: -8%;
  bottom: 18%;
  animation: shot-float 6s .4s ease-in-out infinite;
}
.hero-float.f2 {
  right: -4%;
  top: 12%;
  animation: shot-float 8s .8s ease-in-out infinite reverse;
}

@keyframes hero-in {
  from { opacity: 0; transform: translateY(18px); }
  to { opacity: 1; transform: none; }
}
@keyframes shot-float {
  0%, 100% { transform: perspective(1200px) rotateY(-8deg) rotateX(4deg) rotate(1.5deg) translateY(0); }
  50% { transform: perspective(1200px) rotateY(-8deg) rotateX(4deg) rotate(1.5deg) translateY(-10px); }
}

/* ═══════════ 科目横向漫游 ═══════════ */
/* 下滑仅横移（全端）：280vh 滚动区 + sticky 视口，页面滚动经过时驱动图谱横向平移（滚动驱动，恢复原行为） */
.kb-subjects {
  position: relative;
  height: 280vh;
}
.subjects-sticky {
  position: sticky;
  top: 0;
  height: 100vh;
  display: flex;
  align-items: center;
  overflow: hidden;
}
.subjects-layout {
  display: grid;
  grid-template-columns: 320px 1fr;
  gap: 44px;
  align-items: center;
  width: 100%;
  padding: 0 6vw;
}
.subjects-copy { padding-left: 2vw; }
.section-kicker {
  font-size: 12px;
  letter-spacing: 3px;
  text-transform: uppercase;
  color: var(--brand-1);
  font-weight: 700;
  margin: 0 0 10px;
}
.section-title {
  font-size: clamp(30px, 4vw, 48px);
  font-weight: 800;
  line-height: 1.12;
  margin: 0 0 14px;
}
.grad {
  background: var(--kb-grad);
  background-size: 260% 100%;
  -webkit-background-clip: text;
  background-clip: text;
  color: transparent;
  animation: grad-flow 10s ease-in-out infinite alternate;
}
.section-desc { color: var(--text2); font-size: 15px; line-height: 1.8; margin: 0; max-width: 460px; }
.subjects-progress {
  margin-top: 28px;
  width: 180px;
  height: 4px;
  border-radius: 4px;
  background: var(--btn-bg);
  overflow: hidden;
}
.progress-fill {
  height: 100%;
  border-radius: 4px;
  background: linear-gradient(90deg, var(--brand-1), var(--brand-2));
  transition: width .1s linear;
}
.subjects-hint {
  margin-top: 12px;
  font-size: 13px;
  color: var(--text2);
}

.subjects-viewport {
  overflow: hidden;
  mask-image: linear-gradient(90deg, transparent 0, #000 5%, #000 96%, transparent 100%);
}
.subjects-track {
  display: flex;
  gap: 20px;
  width: max-content;
  will-change: transform;
}

.subject-card {
  position: relative;
  width: 292px;
  min-height: 360px;
  display: flex;
  flex-direction: column;
  padding: 26px 24px 22px;
  border-radius: 26px;
  background: var(--card-bg);
  border: 1px solid var(--border);
  box-shadow: var(--shadow-1);
  backdrop-filter: blur(10px);
  cursor: pointer;
  overflow: hidden;
  transition: transform .35s ease, border-color .35s ease, box-shadow .35s ease;
}
.subject-card:hover {
  transform: translateY(-8px);
  border-color: color-mix(in srgb, var(--accent, var(--brand-1)) 55%, var(--border));
  box-shadow: 0 26px 60px color-mix(in srgb, var(--accent, var(--brand-1)) 22%, transparent);
}
.subject-count {
  margin-left: auto;
  font-size: 11px; font-weight: 600;
  color: var(--brand-1);
  background: color-mix(in srgb, var(--brand-1) 12%, transparent);
  border: 1px solid color-mix(in srgb, var(--brand-1) 25%, transparent);
  padding: 2px 9px; border-radius: 999px;
}
.subject-card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 22px;
}
.subject-emoji {
  width: 52px;
  height: 52px;
  border-radius: 16px;
  background: color-mix(in srgb, var(--accent, var(--brand-1)) 14%, transparent);
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 26px;
}
.subject-group {
  font-size: 12px;
  color: var(--text2);
  background: var(--btn-bg);
  border: 1px solid var(--border);
  padding: 4px 10px;
  border-radius: 999px;
}
.subject-name { font-size: 21px; font-weight: 700; margin: 0 0 10px; }
.subject-desc { font-size: 14px; color: var(--text2); line-height: 1.7; margin: 0; flex: 1; }
.subject-foot { margin-top: 20px; }
.subject-go {
  font-size: 14px;
  font-weight: 600;
  color: var(--accent, var(--brand-1));
}
.subject-card:hover .subject-go::after { content: ' →'; }
.subject-more {
  border-style: dashed;
  justify-content: center;
  text-align: center;
  align-items: center;
}
.subject-more .subject-name { margin-top: 14px; }
.subject-shine {
  position: absolute;
  top: -60%;
  left: -30%;
  width: 60%;
  height: 180%;
  background: linear-gradient(90deg, transparent, rgba(255, 255, 255, 0.06), transparent);
  transform: rotate(24deg);
  transition: left .6s ease;
}
.subject-card:hover .subject-shine { left: 130%; }

/* ═══════════ 功能特性 ═══════════ */
.kb-features, .kb-feed {
  padding: 60px 0 20px;
}
.feature-grid {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 18px;
}
.feature-card {
  position: relative;
  padding: 24px;
  border-radius: 22px;
  background: var(--card-bg);
  border: 1px solid var(--border);
  box-shadow: var(--shadow-1);
  cursor: default;
  transition: transform .3s ease, border-color .3s ease, box-shadow .3s ease;
  overflow: hidden;
}
.feature-card:hover {
  transform: translateY(-3px);
  border-color: color-mix(in srgb, var(--brand-1) 40%, var(--border));
}
.feature-cta {
  display: flex; flex-wrap: wrap; gap: 12px; justify-content: center;
  margin-top: 32px;
}
.feature-cta-btn {
  display: inline-flex; align-items: center;
  padding: 11px 22px; border-radius: 999px;
  text-decoration: none; font-size: 14px; font-weight: 600;
  background: linear-gradient(135deg, rgba(59,130,246,.28), rgba(37,99,235,.16));
  border: 1px solid rgba(59,130,246,.5);
  color: var(--text1);
}
.feature-cta-btn.ghost {
  background: transparent;
  border-color: var(--border);
}
/* 联系我们 */
.kb-contact { padding: 56px 0 24px; }
.contact-grid {
  display: grid; grid-template-columns: repeat(3, 1fr); gap: 16px; margin-top: 28px;
}
.contact-card {
  padding: 22px 20px; border-radius: 18px;
  background: var(--bg-soft); border: 1px solid var(--border);
}
.contact-label { font-size: 12px; color: var(--text2); margin-bottom: 8px; }
.contact-value { font-size: 15px; color: var(--text1); text-decoration: none; font-weight: 600; }
.contact-value:hover { color: var(--brand-1); }
@media (max-width: 900px) {
  .feature-grid { grid-template-columns: repeat(2, 1fr); }
  .contact-grid { grid-template-columns: 1fr; }
}
.feed-stats {
  margin-top: 26px;
  display: grid;
  grid-template-columns: repeat(5, 1fr);
  gap: 14px;
}
.feed-stat {
  display: flex; flex-direction: column; align-items: center; gap: 6px;
  padding: 22px 10px;
  border-radius: 16px;
  background: var(--bg-soft);
  border: 1px solid var(--border);
  transition: transform .2s, border-color .2s;
}
.feed-stat:hover { transform: translateY(-3px); border-color: color-mix(in srgb, var(--brand-1) 40%, transparent); }
.feed-stat b {
  font-size: 30px; font-weight: 800; line-height: 1;
  background: linear-gradient(120deg, var(--brand-1), var(--brand-2));
  -webkit-background-clip: text; background-clip: text; color: transparent;
}
.feed-stat span { font-size: 12.5px; color: var(--text2); }
@media (max-width: 720px) {
  .feed-stats { grid-template-columns: repeat(2, 1fr); }
}

.kb-recent {
  padding: 80px 0 56px;
}
.container {
  max-width: var(--layout-max-width);
  margin: 0 auto;
  padding: 0 var(--layout-padding);
}
.kb-features .section-desc, .kb-recent .section-desc { margin-bottom: 40px; }

.feature-grid {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 18px;
}
.feature-card {
  position: relative;
  padding: 24px;
  border-radius: 22px;
  background: var(--card-bg);
  border: 1px solid var(--border);
  box-shadow: var(--shadow-1);
  cursor: pointer;
  transition: transform .3s ease, border-color .3s ease, box-shadow .3s ease;
  overflow: hidden;
}
.feature-card:hover {
  transform: translateY(-5px);
  border-color: color-mix(in srgb, var(--brand-1) 45%, var(--border));
  box-shadow: 0 20px 46px color-mix(in srgb, var(--brand-1) 16%, transparent);
}
.feature-card.is-ai {
  border: 1px solid color-mix(in srgb, var(--brand-2) 55%, var(--border));
  background: linear-gradient(150deg, color-mix(in srgb, var(--brand-1) 10%, var(--card-bg)), var(--card-bg));
}
.feature-icon { font-size: 30px; margin-bottom: 14px; }
.feature-title-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 8px;
}
.feature-title { font-size: 17px; font-weight: 700; margin: 0; }
.feature-tag {
  font-size: 11px;
  padding: 3px 9px;
  border-radius: 999px;
  white-space: nowrap;
  background: color-mix(in srgb, #10b981 14%, transparent);
  color: #10b981;
  border: 1px solid color-mix(in srgb, #10b981 32%, transparent);
}
.feature-desc { font-size: 13.5px; color: var(--text2); line-height: 1.7; margin: 0; }
.feature-arrow {
  position: absolute;
  right: 18px;
  bottom: 14px;
  color: var(--text2);
  opacity: 0;
  transform: translateX(-6px);
  transition: all .25s;
}
.feature-card:hover .feature-arrow { opacity: 1; transform: translateX(0); color: var(--brand-1); }

/* ═══════════ 最近更新 ═══════════ */
.recent-empty {
  padding: 40px;
  text-align: center;
  color: var(--text2);
  border: 1px dashed var(--border);
  border-radius: 18px;
}

/* ── 移动端专属元素（桌面默认隐藏） ── */
.hero-desc-ext { display: none; }
.hero-explore-btn { display: none; }
.recent-mobile { display: none; }
/* 移动端专属：安卓下载按钮桌面默认隐藏 */
.mobile-only { display: none !important; }

/* ═══════════ 页脚 ═══════════ */
.kb-footer {
  padding: 36px 0 96px;
}
.footer-inner, .footer-main {
  max-width: var(--layout-max-width);
  margin: 0 auto;
  padding: 20px var(--layout-padding);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 20px;
  flex-wrap: wrap;
  border-top: 1px solid var(--border);
}
.footer-main { align-items: flex-start; }
.footer-brand-col { display: flex; flex-direction: column; gap: 6px; }
.footer-slogan { margin: 0; color: var(--text2); font-size: 12.5px; max-width: 320px; line-height: 1.6; }
.footer-links-col { display: flex; gap: 20px; flex-wrap: wrap; }
.footer-brand { font-weight: 600; font-size: 14px; }
.footer-links { display: flex; gap: 14px; }
.footer-link {
  font-size: 13px;
  color: var(--text2);
  text-decoration: none;
  transition: color .2s;
}
.footer-link:hover { color: var(--brand-1); }
.footer-tip { color: var(--text2); font-size: 13px; }
/* 备案信息（ICP/公安） */
.footer-copy { text-align: center; color: var(--text2); font-size: 12px; padding: 14px var(--layout-padding) 0; }
.footer-beian { display: flex; justify-content: center; gap: 20px; margin-top: 10px; padding-top: 10px; border-top: 1px solid color-mix(in srgb, var(--border) 60%, transparent); }
.beian-link { color: var(--text2); font-size: 12px; text-decoration: none; display: inline-flex; align-items: center; gap: 4px; }
.beian-link:hover { color: var(--text1); }
/* 公安备案官方图标：16px 高、等比，RGBA 带透明，深浅色都不突兀 */
.beian-icon { height: 16px; width: auto; display: block; flex-shrink: 0; }

/* ═══════════ 响应式 ═══════════ */
@media (max-width: 1024px) {
  .subjects-layout { grid-template-columns: 1fr; gap: 24px; }
  .subjects-copy { padding-left: 0; }
  .subjects-viewport { width: 100%; }
  .feature-grid { grid-template-columns: repeat(2, 1fr); }
}
/* 平板/手机(触摸设备)：图谱为普通区块 —— 下滑正常滚动跳过图谱区，图谱区左右滑动探索（原生横向滚动） */
@media (pointer: coarse) {
  .kb-subjects { height: auto; padding: 136px 0 88px; } /* 顶部拉开与精选笔记的距离，底部拉开与能力版图的距离 */
  .subjects-sticky { position: static; height: auto; }
  .subjects-viewport {
    overflow-x: auto; overflow-y: hidden;
    scrollbar-width: none; -ms-overflow-style: none;
    -webkit-overflow-scrolling: touch;
    touch-action: pan-x pan-y;
  }
  .subjects-viewport::-webkit-scrollbar { display: none; }
  .subjects-track { user-select: none; gap: 30px; } /* 卡片之间隔开一点 */
}
@media (max-width: 900px) {
  .hero-grid {
    grid-template-columns: 1fr;
    gap: 36px;
  }
  .hero-visual { min-height: 0; order: 2; }
  .hero-copy { text-align: center; }
  .hero-desc { margin-left: auto; margin-right: auto; }
  .hero-cta { justify-content: center; }
  .today-strip { margin-left: auto; margin-right: auto; }
  .hero-stats-inline { justify-content: center; }
  .hero-shot {
    transform: perspective(1200px) rotateX(2deg) rotate(0deg);
    max-width: 520px;
    margin: 0 auto;
  }
  .hero-float.f1 { left: 0; bottom: 10%; }
  .hero-float.f2 { right: 0; top: 8%; }
}

@media (max-width: 720px) {
  .nav-links { display: none; }
  .theme-label { display: none; }
  .mouse-glow { display: none; }
  .subject-card { width: 258px; min-height: 330px; }
  .kb-hero { min-height: auto; padding: 100px 16px 28px; }
  .hero-title { font-size: clamp(32px, 9vw, 40px); }
  .hero-title-accent { display: block; }
  .hero-tagline { font-size: 15px; }
  .hero-desc { font-size: 14px; margin-bottom: 20px; }
  .hero-float { display: none; }
  .hero-shot { border-radius: 14px; }
  .btn-hero { padding: 12px 20px; font-size: 14px; }
  .recent-mobile {
    display: block;
    width: 100%;
    margin-top: 8px;
    margin-bottom: 36px;
  }
  .kb-recent.desktop-only { display: none; }
  .feature-grid { grid-template-columns: repeat(2, 1fr); gap: 12px; }
  .feature-card {
    padding: 26px 14px;
    min-height: 104px;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    text-align: center;
  }
  .feature-icon { font-size: 26px; margin-bottom: 10px; }
  .feature-title-row { justify-content: center; margin-bottom: 0; }
  .feature-title { font-size: 15px; }
  .feature-tag, .feature-desc, .feature-arrow { display: none; }
  .kb-features { padding: 44px 20px; }
  .kb-recent { padding: 44px 20px 60px; }
  .kb-features .section-desc, .kb-recent .section-desc { margin-bottom: 28px; }
}
@keyframes grad-flow {
  0% { background-position: 0% 50%; }
  100% { background-position: 100% 50%; }
}
</style>