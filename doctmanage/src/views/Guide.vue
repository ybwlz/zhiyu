<!-- 使用引导：如何高效使用知屿知识库 -->
<template>
  <div class="kb-site guide-page">
    <div class="st-grain" aria-hidden="true"></div>
    <div class="st-wrap narrow">
      <header class="st-head">
        <p class="st-kicker">{{ $t('GUIDE · 使用引导') }}</p>
        <h1 class="st-title">{{ $t('使用引导') }}</h1>
        <p class="st-desc">{{ $t('三步上手知屿，把散落的笔记收进一座知识库。') }}</p>
      </header>

      <section class="quick-start reveal">
        <h2 class="sec-title">{{ $t('快速开始 · 3 步') }}</h2>
        <div class="guide-list">
          <div class="guide-step" v-for="(s, i) in quickSteps" :key="s.title">
            <div class="step-no"><span class="st-num">{{ String(i + 1).padStart(2, '0') }}</span></div>
            <div class="step-content" :ref="el => collectStep(el, i)">
              <div class="step-branch"></div>
              <div class="step-body">
                <h3>{{ $t(s.title) }}</h3>
                <p>{{ $t(s.desc) }}</p>
                <div class="step-shot"><img :src="s.img" :alt="$t(s.title)" loading="lazy" /></div>
                <div class="step-tags">
                  <span v-for="tag in s.tags" :key="tag" class="st-tag">{{ $t(tag) }}</span>
                </div>
              </div>
            </div>
          </div>
        </div>
      </section>

      <section class="advanced reveal">
        <h2 class="sec-title">{{ $t('进阶玩法') }}</h2>
        <div class="adv-list">
          <div class="adv-row" v-for="a in advanced" :key="a.title">
            <h3>{{ $t(a.title) }}</h3>
            <p>{{ $t(a.desc) }}</p>
            <div class="step-tags">
              <span v-for="tag in a.tags" :key="tag" class="st-tag">{{ $t(tag) }}</span>
            </div>
          </div>
        </div>
      </section>

      <aside class="tips reveal">
        <h3 class="tips-title"><AppIcon name="sparkles" />{{ $t('小贴士') }}</h3>
        <ul class="tips-list">
          <li v-for="tip in tips" :key="tip">{{ $t(tip) }}</li>
        </ul>
      </aside>

      <div class="page-cta reveal">
        <router-link class="st-btn solid" to="/download">{{ $t('下载客户端') }}</router-link>
        <router-link class="st-btn" to="/contact">{{ $t('联系我们') }}</router-link>
      </div>
    </div>
  </div>
</template>

<script setup>
import { onMounted, onUnmounted } from 'vue'
import '@/design/site.css'
import { useSiteReveal } from '@/design/siteReveal.js'
import AppIcon from '@/design/AppIcon.vue'

useSiteReveal()

// 参天大树滚动动效：以视口中心为准，中间步骤最实，越远离中心越淡并横向滑出（上方往左、下方往右）
// 柔和版：最低不透明度 0.4，最大滑移 32px，文字始终可读
const stepEls = []
const collectStep = (el, i) => { if (el) stepEls[i] = el }
let rafId = null
const updateSteps = () => {
  const vh = window.innerHeight
  const mid = vh / 2
  const maxDist = vh * 0.62
  for (const el of stepEls) {
    if (!el) continue
    const r = el.getBoundingClientRect()
    const c = r.top + r.height / 2
    const dist = Math.abs(c - mid)
    const p = Math.max(0, Math.min(1, 1 - dist / maxDist))
    const dir = c < mid ? -1 : 1
    el.style.opacity = String(0.4 + 0.6 * p)
    el.style.transform = 'translateX(' + ((1 - p) * dir * 32).toFixed(1) + 'px)'
  }
}
const onScroll = () => {
  if (rafId) return
  rafId = requestAnimationFrame(() => { rafId = null; updateSteps() })
}
onMounted(() => {
  window.addEventListener('scroll', onScroll, { passive: true })
  updateSteps()
})
onUnmounted(() => {
  window.removeEventListener('scroll', onScroll)
  if (rafId) cancelAnimationFrame(rafId)
})

// 快速开始 3 步：每步一句话 + 一张真实产品截图（与功能页同一套墨白实截；
// 旧 public/guide/step-*.jpg 是暖纸双栏旧版，不再冒充现状）
const quickSteps = [
  {
    title: '写下第一篇笔记',
    desc: '书房点「+ 新建笔记」，在编辑器里写下来——支持 Markdown、公式与图片，写完点保存。',
    img: '/shots/feat-edit.jpg',
    tags: ['编辑器', 'Markdown', 'LaTeX 公式'],
  },
  {
    title: '在阅览室读起来',
    desc: '把笔记放进阅览室，打开全屏阅读，读完进档案；进度自动同步，换设备接着读。',
    img: '/shots/feat-docs.jpg',
    tags: ['全屏阅读', '阅读进度', '读完归档'],
  },
  {
    title: '去广场逛逛',
    desc: '看别人的公开笔记，喜欢就一键加入书房，慢慢读；也可以写点什么，发一篇。',
    img: '/shots/feat-notes.jpg',
    tags: ['信息流', '热门榜', '一键加入'],
  },
]

// 进阶：其余能力各一句话，不再各占一个大步骤
const advanced = [
  {
    title: '编辑器：所见即所得',
    desc: '写的时候看到的就是排好的样子，Markdown 标记不会露出来；公式、表格、代码块、图片都能直接插，批注与手写贴在正文旁边，草稿自动保存防丢。',
    tags: ['所见即所得', '代码高亮', '自动暂存'],
  },
  {
    title: 'AI 助手：全站智能体',
    desc: '右下角悬浮球打开：优先检索你的笔记作答，也能联网搜索；在编辑器里可直接帮你改笔记，修改以红绿 diff 展示，逐条接受或拒绝。',
    tags: ['检索问答', '联网搜索', '红绿 diff'],
  },
  {
    title: '阅读批注与互动',
    desc: '阅读页段落旁可写批注、贴手写图；选中文字可引用定位到评论；点赞、收藏、评论、评分都能赚知屿币。',
    tags: ['段落批注', '引用评论', '点赞/评分'],
  },
  {
    title: '知屿币商城与通知',
    desc: '互动获得的知屿币去商城兑换主题、头像框、徽章、导航栏样式，买了就能换上；顶栏铃铛收通知（被赞、被评论、被回复、系统公告）。',
    tags: ['知屿币', '主题兑换', '通知'],
  },
  {
    title: '个性化与成长',
    desc: '主题在设置里换：默认墨白，还有玄黑、蓝天、暖纸，换上立刻全站生效；设置页还能管理资料、换头像、改密码，个人主页有学习热力图、贡献统计与公开笔记。',
    tags: ['主题切换', '设置页', '学习热力图'],
  },
]

const tips = [
  'AI 助手（右下角悬浮球）全站可用：既回答知识库相关问题，也能在书房帮你构建整篇笔记（生成 → 预览 → 确认）。',
  '公式在阅览室、在线阅读、编辑器三处均已接入 MathJax 渲染；打印页面自动隐藏导航与按钮，公式正常输出。',
  '公开笔记默认可下载、可添加；作者可设「收费 N 知屿币」或「仅预览」，未购买者只能看到前 500 字。',
  '批注/书签挂在具体文字后：默认只显示小标记，点击展开内容；选中文字再点「加书签」最快。',
  '搜索框关键词会同时高亮阅览室侧栏与正文匹配内容，并自动展开全部分组。',
  '「动态」只记录你自己的笔记变更；主题在设置里换，默认墨白，玄黑、蓝天、暖纸也都在那儿。',
]
</script>

<style scoped>
.guide-page { background: var(--st-bg); }
.guide-page .st-wrap { overflow-x: clip; }

/* ── 树干 + 树枝布局 ── */
.guide-list { position: relative; display: flex; flex-direction: column; gap: 28px; }
/* 树干：贯穿左侧的细长竖线 */
.guide-list::before {
  content: ''; position: absolute; left: 19px; top: 26px; bottom: 26px;
  width: 2px; border-radius: 2px;
  background: rgba(154, 106, 53, .35);
}
.guide-step { display: flex; align-items: flex-start; gap: 0; position: relative; }
/* 节点：树干上的纸面圆形序号 */
.step-no {
  flex-shrink: 0; width: 40px; height: 40px; border-radius: 50%;
  display: inline-flex; align-items: center; justify-content: center;
  background: var(--st-card);
  border: 1.5px solid var(--st-copper);
  box-shadow: 0 0 0 4px var(--st-bg);
  position: relative;
  z-index: 1;
}
.step-no .st-num { font-size: 14px; }
/* 内容：树枝横线 + 卡片 */
.step-content { flex: 1; display: flex; align-items: flex-start; gap: var(--sp-4); min-width: 0; }
.step-branch {
  width: 34px; height: 2px; flex-shrink: 0; margin-top: 20px; border-radius: 2px;
  background: rgba(154, 106, 53, .35);
}
.step-body {
  flex: 1; min-width: 0;
  padding: var(--sp-6) 26px; border-radius: 18px;
  background: var(--st-card); border: 1px solid var(--st-line);
  transition: transform .3s, border-color .3s;
}
.step-body:hover {
  transform: translateY(-3px);
  border-color: rgba(154, 106, 53, .45);
}
/* 滚动驱动动效：opacity/transform 由 JS 按视口位置连续设置（中间实、两侧淡出滑移） */
.guide-step .step-content { will-change: transform, opacity; }
.step-body h3 { font-family: var(--st-serif); font-size: 19px; margin: 0 0 var(--sp-2); }
.step-body p { font-size: 14.5px; line-height: 1.8; color: var(--st-mute); margin: 0 0 14px; }
.step-tags { display: flex; gap: var(--sp-2); flex-wrap: wrap; }

/* 截图：真实产品截图，按原比例展示 */
.step-shot { margin: 0 0 14px; }
.step-shot img { display: block; width: 100%; border-radius: var(--r-md); border: 1px solid var(--st-line); }

/* 区块标题与进阶区 */
.sec-title { font-family: var(--st-serif); font-size: 19px; margin: 0 0 14px; }
.quick-start { margin-top: var(--sp-2); }
.advanced { margin-top: 32px; }
.adv-list { display: flex; flex-direction: column; gap: 14px; }
.adv-row {
  padding: 20px 22px; border-radius: 18px;
  background: var(--st-card); border: 1px solid var(--st-line);
}
.adv-row h3 { font-family: var(--st-serif); font-size: 17px; margin: 0 0 6px; }
.adv-row p { font-size: 14px; line-height: 1.8; color: var(--st-mute); margin: 0 0 var(--sp-3); }

.tips {
  margin-top: 36px;
  padding: 26px 28px;
  border-radius: 18px;
  background: var(--st-bg-soft);
  border: 1px solid var(--st-line);
}
.tips-title {
  display: flex; align-items: center; gap: var(--sp-2);
  margin: 0 0 14px; font-size: var(--fs-lg); font-family: var(--st-serif);
}
.tips-title :deep(svg) { width: 18px; height: 18px; color: var(--st-copper); }
.tips-list { margin: 0; padding: 0; list-style: none; }
.tips-list li {
  padding: 10px 0;
  border-top: 1px solid var(--st-line);
  color: var(--st-ink2); font-size: 14px; line-height: 1.8;
}
.tips-list li:last-child { border-bottom: 1px solid var(--st-line); }

.page-cta { display: flex; flex-wrap: wrap; gap: var(--sp-3); justify-content: center; padding: 40px 0 0; }

@media (max-width: 720px) {
  .guide-list::before { left: 15px; }
  .step-no { width: 32px; height: 32px; }
  .step-no .st-num { font-size: var(--fs-sm); }
  .step-branch { width: 18px; margin-top: var(--sp-4); }
  .step-body { padding: 20px 18px; }
}
</style>
