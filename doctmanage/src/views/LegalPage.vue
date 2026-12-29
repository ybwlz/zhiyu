<!-- 服务条款 / 隐私协议（PC 端独立页面，移动端由登录页弹窗承载） -->
<template>
  <div class="kb-site legal-page">
    <div class="st-grain" aria-hidden="true"></div>
    <div class="st-wrap narrow">
      <header class="legal-head">
        <div class="legal-head-main">
          <p class="st-kicker">{{ isTerms ? 'TERMS OF SERVICE · 服务条款' : 'PRIVACY POLICY · 隐私协议' }}</p>
          <h1 class="st-title"><span class="st-seal-xs" aria-hidden="true">屿</span>{{ isTerms ? '服务条款' : '隐私协议' }}</h1>
          <p class="legal-meta">最后更新：<template v-if="updatedDate">{{ updatedDate }} · </template>适用于知屿全部服务</p>
        </div>
        <button class="legal-back" @click="pageBack">← 返回</button>
      </header>

      <div class="legal-body">
        <section v-for="(sec, i) in sections" :key="sec.title" class="legal-sec reveal">
          <h2 class="legal-sec-title"><span class="st-num">{{ String(i + 1).padStart(2, '0') }}</span>{{ sec.title }}</h2>
          <p v-for="(p, j) in sec.paras" :key="j" class="legal-para" :class="{ 'is-bold': p.includes('加粗') || j === 0 }">{{ p }}</p>
        </section>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { TERMS_SECTIONS, PRIVACY_SECTIONS } from '@/constants/legal.js'
import '@/design/site.css'
import { useSiteReveal } from '@/design/siteReveal.js'

useSiteReveal()

const route = useRoute()
const router = useRouter()
const isTerms = computed(() => route.path === '/terms')
const sections = computed(() => (isTerms.value ? TERMS_SECTIONS : PRIVACY_SECTIONS))
// 条款日期与更新日志同批：读 /changelog.xml（由 scripts/gen-changelog-rss.mjs 从
// Changelog.vue 生成）的 lastBuildDate，不再硬编码；读不到时退回当前页面的
// lastModified（即本次构建/部署时间），再读不到就不显示日期。
const updatedDate = ref('')
const fmtDate = (d) => {
  if (!d || Number.isNaN(d.getTime())) return ''
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}
onMounted(async () => {
  try {
    const r = await fetch('/changelog.xml', { cache: 'no-store' })
    if (r.ok) {
      const m = (await r.text()).match(/<lastBuildDate>([^<]+)<\/lastBuildDate>/)
      if (m) updatedDate.value = fmtDate(new Date(m[1]))
    }
  } catch { /* 忽略，走 fallback */ }
  if (!updatedDate.value) updatedDate.value = fmtDate(new Date(document.lastModified))
})
// 与设置页同款返回：回上一页，无历史时回首页
const pageBack = () => {
  if (window.history.length > 1) router.back()
  else router.push('/')
}
</script>

<style scoped>
.legal-page { background: var(--st-bg); }
.legal-page .st-wrap { max-width: 780px; }

/* 标题区：左标题 + 右侧返回按钮 */
.legal-head {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: var(--sp-4);
  flex-wrap: wrap;
  margin-bottom: 40px;
  padding-bottom: 28px;
  border-bottom: 2px solid var(--st-ink);
}
.legal-head-main { min-width: 0; }
.legal-head .st-title { margin-bottom: 10px; }
.legal-meta { font-size: var(--fs-md); color: var(--st-mute); margin: 0; }
.legal-back {
  background: transparent;
  border: none;
  color: var(--st-mute);
  font-size: var(--fs-md);
  font-weight: var(--fw-bold);
  letter-spacing: 2px;
  padding: 10px var(--sp-3);
  line-height: 1.6;
  cursor: pointer;
  font-family: inherit;
  transition: color .15s;
  flex-shrink: 0;
}
.legal-back:hover { color: var(--st-copper); }

/* 正文：连续文书体，章节间以细线分隔（不用卡片） */
.legal-body { display: flex; flex-direction: column; }
.legal-sec { padding: 30px 0; border-bottom: 1px solid var(--st-line); }
.legal-sec:first-child { padding-top: 0; }
.legal-sec-title {
  font-family: var(--st-serif);
  font-size: 21px;
  font-weight: var(--fw-bold);
  margin: 0 0 var(--sp-4);
  display: flex;
  align-items: baseline;
  gap: 14px;
}
.legal-sec-title .st-num { font-size: var(--fs-base); flex: none; }
.legal-para {
  font-size: 14.5px;
  line-height: 1.9;
  color: var(--st-mute);
  margin: 0 0 var(--sp-3);
}
.legal-para:last-child { margin-bottom: 0; }
.legal-para.is-bold { color: var(--st-ink); font-weight: var(--fw-semi); }

@media (max-width: 720px) {
  .legal-head { margin-bottom: 28px; padding-bottom: 20px; }
  .legal-sec { padding: var(--sp-6) 0; }
  .legal-sec-title { font-size: 19px; }
}
</style>
