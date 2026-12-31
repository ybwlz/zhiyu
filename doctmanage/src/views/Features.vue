<!-- 官网 · 功能一览：场景 + 界面截图（示例数据），不跳应用、不逼登录 -->
<template>
  <div class="kb-site features-page">
    <div class="st-grain" aria-hidden="true"></div>
    <div class="st-wrap">
      <header class="st-head">
        <p class="st-kicker">{{ $t('FEATURES · 功能一览') }}</p>
        <h1 class="st-title">{{ $t('为“记得住”而做的事') }}</h1>
        <p class="st-desc">{{ $t('从采集、整理到复习，覆盖个人知识库的完整链路。以下为当前版本界面示意（墨白主题，示例数据），无需登录即可浏览。') }}</p>
      </header>

      <!-- 场景展示：图文交替 -->
      <section
        v-for="(s, i) in showcases"
        :key="s.title"
        class="show-block reveal"
        :class="{ flip: i % 2 === 1 }"
      >
        <div class="show-copy">
          <p class="show-kicker"><span class="st-num">{{ String(i + 1).padStart(2, '0') }}</span> — {{ s.kicker }}</p>
          <h2 class="show-title">{{ $t(s.title) }}</h2>
          <p class="show-desc">{{ $t(s.desc) }}</p>
          <ul class="show-points">
            <li v-for="p in s.points" :key="p"><AppIcon name="check" class="show-check" />{{ $t(p) }}</li>
          </ul>
        </div>
        <div class="show-shot">
          <img :src="s.img" :alt="$t(s.title)" loading="lazy" />
        </div>
      </section>

      <!-- 其余能力：编号索引 -->
      <section class="more-block reveal">
        <header class="st-sec-head">
          <p class="st-sec-kicker">{{ $t('MORE · 更多能力') }}</p>
          <h2 class="st-sec-title">{{ $t('不止截图里的这些') }}</h2>
        </header>
        <ol class="feat-list">
          <li class="feat-item" v-for="(f, i) in moreFeatures" :key="f.title">
            <span class="st-num feat-no">{{ String(i + 1).padStart(2, '0') }}</span>
            <span class="st-ic"><AppIcon :name="featIcon(f.title)" /></span>
            <div class="feat-body">
              <h3 class="feat-title">{{ $t(f.title) }}<span class="st-tag">{{ $t(f.tag) }}</span></h3>
              <p class="feat-desc">{{ $t(f.desc) }}</p>
            </div>
          </li>
        </ol>
      </section>

      <!-- 为什么做成自己的知识库：宣言式 -->
      <section class="why-block reveal">
        <p class="st-sec-kicker">{{ $t('WHY · 为什么是自己的知识库') }}</p>
        <p class="why-text">{{ $t('不替你思考，') }}<em>{{ $t('只替你把思考留住。') }}</em></p>
        <ul class="why-list">
          <li>
            <b>{{ $t('本地优先的阅读体验') }}</b>
            <span>{{ $t('网页、桌面、手机共用一套内容，打开就能读。') }}</span>
          </li>
          <li>
            <b>{{ $t('为学习场景设计') }}</b>
            <span>{{ $t('科目组织、间隔复习、批注涂鸦，对着 408 / 数学长期积累。') }}</span>
          </li>
          <li>
            <b>{{ $t('AI 服务于你的笔记') }}</b>
            <span>{{ $t('问答与改写基于你的知识库检索，而不是空泛闲聊。') }}</span>
          </li>
        </ul>
      </section>

      <div class="page-cta reveal">
        <router-link class="st-btn solid" to="/download">{{ $t('下载客户端') }}</router-link>
        <router-link class="st-btn" to="/guide">{{ $t('使用引导') }}</router-link>
        <router-link class="st-btn" to="/contact">{{ $t('联系我们') }}</router-link>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { kbConfig } from '@/constants/homeConfig.js'
import '@/design/site.css'
import { useSiteReveal } from '@/design/siteReveal.js'
import AppIcon from '@/design/AppIcon.vue'

useSiteReveal()

const { features } = kbConfig

// 功能图标：与 Home.vue 同一份映射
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

const showcases = [
  {
    kicker: 'TODAY',
    title: '打开就是今天',
    desc: '登录后落地页是首页：继续阅读、最近更新、今日待复习一眼可见，减少在菜单里找入口的时间。',
    points: ['继续阅读直达', '最近更新 / 今日待复习', '连续学习天数一眼可见'],
    img: '/shots/feat-learn.webp',
  },
  {
    kicker: 'EDITOR',
    title: 'Markdown 编辑器',
    desc: '标题、列表、公式、代码、图片、批注、手绘都在同一工具栏；支持自动草稿与公开/私密切换。',
    points: ['公式 / 代码 / 表格 / 容器', '批注与手绘', 'AI 改写入口'],
    img: '/shots/feat-edit.webp',
  },
  {
    kicker: 'READING',
    title: '阅览室',
    desc: '正在读一张大卡片带进度，桌上的书等你翻开；点一本进全屏阅读，点正文中央唤出工具栏（目录/排版/书签/搜索）。信息 / 提示 / 警告容器与 LaTeX 公式渲染与编辑区一致。',
    points: ['正在读 + 桌上的书', '全屏阅读 + 工具栏', '沉浸阅读'],
    img: '/shots/feat-docs.webp',
  },
  {
    kicker: 'DISCOVER',
    title: '笔记广场',
    desc: '公开笔记按科目浏览与搜索，热门榜与最新收录帮你发现别人整理好的结构。',
    points: ['科目筛选与排序', '点赞 / 收藏 / 加入书房', '热门与最新'],
    img: '/shots/feat-notes.webp',
  },
  {
    kicker: 'AI',
    title: '知屿 AI 助手',
    desc: '基于你的知识库检索作答：总结要点、出题、用更简单的话讲一遍。对话里可直接打开相关笔记。',
    points: ['围绕库内笔记问答', '一键总结 / 出题 / 讲解', '与笔记上下文联动'],
    img: '/shots/feat-ai.webp',
  },
]

// 未在截图区展开的能力（配置里后半段）
const moreFeatures = computed(() => {
  const shown = new Set(['Markdown 编辑', '全文检索'])
  return features.filter((f) => !shown.has(f.title)).slice(0, 6)
})
</script>

<style scoped>
.features-page { background: var(--st-bg); }

/* 场景展示：图文交替 */
.show-block {
  display: grid;
  grid-template-columns: 1fr 1.15fr;
  gap: 56px;
  align-items: center;
  padding: 32px 0;
  border-top: 1px solid var(--st-line);
}
.show-block.flip { direction: rtl; }
.show-block.flip > * { direction: ltr; }
.show-kicker {
  display: flex;
  align-items: baseline;
  gap: 10px;
  font-size: var(--fs-sm);
  letter-spacing: 2.5px;
  color: var(--st-copper);
  font-weight: var(--fw-bold);
  margin: 0 0 14px;
}
.show-kicker .st-num { font-size: var(--fs-base); }
.show-title {
  font-family: var(--st-serif);
  font-size: clamp(24px, 3vw, 32px);
  font-weight: var(--fw-bold);
  margin: 0 0 var(--sp-3);
}
.show-desc { margin: 0 0 18px; color: var(--st-mute); line-height: 1.8; font-size: var(--fs-base); }
.show-points { margin: 0; padding: 0; list-style: none; }
.show-points li {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 9px 0;
  border-top: 1px solid var(--st-line);
  font-size: 14px;
  color: var(--st-ink2);
}
.show-points li:last-child { border-bottom: 1px solid var(--st-line); }
.show-check { width: 15px !important; height: 15px !important; color: var(--st-copper); }

.show-shot {
  border-radius: 18px;
  overflow: hidden;
  border: 1px solid var(--st-line);
  background: var(--st-card);
  box-shadow: 0 24px 56px rgba(72, 52, 28, .13);
}
.show-shot img {
  display: block;
  width: 100%;
  height: auto;
  vertical-align: middle;
}

/* 更多能力：编号索引 */
.more-block { padding: 48px 0 var(--sp-2); }
.feat-list {
  margin: 0;
  padding: 0;
  list-style: none;
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0 64px;
}
.feat-item {
  display: flex;
  gap: 18px;
  padding: 18px 0;
  border-top: 1px solid var(--st-line);
}
.feat-no { font-size: var(--fs-base); width: 28px; flex: none; padding-top: 5px; }
.feat-body { min-width: 0; }
.feat-title { font-size: 17px; font-weight: var(--fw-bold); margin: 0 0 6px; }
.feat-title .st-tag { margin-left: var(--sp-2); vertical-align: 2px; }
.feat-desc { font-size: 14px; color: var(--st-mute); line-height: 1.75; margin: 0; }

/* 为什么：宣言式 */
.why-block { padding: 56px 0 var(--sp-2); text-align: center; }
.why-block .st-sec-kicker { margin-bottom: 22px; }
.why-text {
  font-family: var(--st-serif);
  font-size: clamp(26px, 3.6vw, 38px);
  font-weight: var(--fw-semi);
  line-height: 1.5;
  margin: 0 auto 32px;
  max-width: 720px;
}
.why-text em { font-style: normal; color: var(--st-copper); }
.why-list {
  margin: 0 auto;
  padding: 0;
  list-style: none;
  max-width: 760px;
  text-align: left;
}
.why-list li {
  display: flex;
  align-items: baseline;
  gap: 20px;
  padding: 14px var(--sp-1);
  border-top: 1px solid var(--st-line);
}
.why-list li:last-child { border-bottom: 1px solid var(--st-line); }
.why-list b { font-size: var(--fs-lg); flex: none; min-width: 190px; }
.why-list span { font-size: 14px; color: var(--st-mute); line-height: 1.7; }

.page-cta { display: flex; flex-wrap: wrap; gap: var(--sp-3); justify-content: center; padding: 40px 0 0; }

@media (max-width: 900px) {
  .show-block,
  .show-block.flip {
    grid-template-columns: 1fr;
    direction: ltr;
    gap: var(--sp-6);
    padding: 36px 0;
  }
  .feat-list { grid-template-columns: 1fr; gap: 0; }
  .feat-no { width: 22px; }
  .why-list li { flex-direction: column; gap: var(--sp-1); }
  .why-list b { min-width: 0; }
}
</style>
