<!-- 官网 · 功能一览：场景 + 真机截图，不跳应用、不逼登录 -->
<template>
  <div class="site-page features-page">
    <div class="page-header">
      <p class="kicker">FEATURES</p>
      <h1 class="title">功能<span class="grad">一览</span></h1>
      <p class="desc">从采集、整理到复习，覆盖个人知识库的完整链路。以下为产品实拍界面，无需登录即可浏览。</p>
    </div>

    <!-- 场景展示：图文交替 -->
    <section
      v-for="(s, i) in showcases"
      :key="s.title"
      class="show-block"
      :class="{ flip: i % 2 === 1 }"
    >
      <div class="show-copy">
        <p class="show-kicker">{{ s.kicker }}</p>
        <h2 class="show-title">{{ s.title }}</h2>
        <p class="show-desc">{{ s.desc }}</p>
        <ul class="show-points">
          <li v-for="p in s.points" :key="p">{{ p }}</li>
        </ul>
      </div>
      <div class="show-shot">
        <img :src="s.img" :alt="s.title" loading="lazy" />
      </div>
    </section>

    <!-- 其余能力速览 -->
    <section class="more-block">
      <h2 class="block-title">更多能力</h2>
      <div class="feat-grid">
        <article class="feat-card" v-for="f in moreFeatures" :key="f.title">
          <div class="feat-icon">{{ f.icon }}</div>
          <div class="feat-head">
            <h3>{{ f.title }}</h3>
            <span class="feat-tag">{{ f.tag }}</span>
          </div>
          <p>{{ f.desc }}</p>
        </article>
      </div>
    </section>

    <section class="feat-block">
      <h2 class="block-title">为什么做成「自己的知识库」</h2>
      <ul class="block-list">
        <li><b>本地优先的阅读体验</b>：网页、桌面、手机共用一套内容，打开就能读。</li>
        <li><b>为学习场景设计</b>：科目组织、间隔复习、批注涂鸦，对着 408 / 数学长期积累。</li>
        <li><b>AI 服务于你的笔记</b>：问答与改写基于你的知识库检索，而不是空泛闲聊。</li>
      </ul>
    </section>

    <div class="page-cta">
      <router-link class="btn primary" to="/download">下载客户端</router-link>
      <router-link class="btn ghost" to="/guide">使用引导</router-link>
      <router-link class="btn ghost" to="/contact">联系我们</router-link>
    </div>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { kbConfig } from '@/constants/homeConfig.js'

const { features } = kbConfig

const showcases = [
  {
    kicker: 'TODAY',
    title: '打开就是今天',
    desc: '登录后落地页是「学习」：待复习、收藏、快速记录一眼可见，减少在菜单里找入口的时间。',
    points: ['待复习与收藏直达', '今日阅读 / AI 额度 / 知屿币', '随手记一句就能进编辑器'],
    img: '/shots/app-learn.png?v=3',
  },
  {
    kicker: 'EDITOR',
    title: 'Markdown 编辑器',
    desc: '标题、列表、公式、代码、图片、批注、手绘都在同一工具栏；支持自动草稿与公开/私密切换。',
    points: ['公式 / 代码 / 表格 / 容器', '批注与手绘', 'AI 改写入口'],
    img: '/shots/app-edit.png?v=3',
  },
  {
    kicker: 'READING',
    title: '阅览室',
    desc: '左侧目录、中间正文、右侧大纲；信息 / 提示 / 警告容器与 LaTeX 公式渲染与编辑区一致。',
    points: ['三栏阅读布局', '大纲随滚动定位', '沉浸阅读'],
    img: '/shots/app-docs.png?v=3',
  },
  {
    kicker: 'DISCOVER',
    title: '笔记广场',
    desc: '公开笔记按科目浏览与搜索，热门榜与最新收录帮你发现别人整理好的结构。',
    points: ['科目筛选与排序', '点赞 / 收藏 / 加入书房', '热门与最新'],
    img: '/shots/app-notes.png?v=3',
  },
  {
    kicker: 'AI',
    title: '知屿 AI 助手',
    desc: '基于你的知识库检索作答：总结要点、出题、用更简单的话讲一遍。对话里可直接打开相关笔记。',
    points: ['围绕库内笔记问答', '一键总结 / 出题 / 讲解', '与笔记上下文联动'],
    img: '/shots/app-ai.png?v=3',
  },
]

// 未在截图区展开的能力（配置里后半段）
const moreFeatures = computed(() => {
  const shown = new Set(['Markdown 编辑', '全文检索'])
  return features.filter((f) => !shown.has(f.title)).slice(0, 6)
})
</script>

<style scoped>
.features-page { max-width: 1080px; margin: 0 auto; padding: 96px 24px 80px; }
.page-header { text-align: center; margin-bottom: 48px; }
.kicker { font-size: 12px; letter-spacing: .18em; color: var(--text2); margin: 0 0 10px; }
.title { font-size: 36px; font-weight: 800; margin: 0 0 12px; color: var(--text1); }
.grad {
  background: linear-gradient(120deg, var(--brand-1), var(--brand-2));
  -webkit-background-clip: text; background-clip: text; color: transparent;
}
.desc { color: var(--text2); margin: 0 auto; max-width: 560px; line-height: 1.7; }

.show-block {
  display: grid;
  grid-template-columns: 1fr 1.15fr;
  gap: 36px;
  align-items: center;
  margin-bottom: 56px;
}
.show-block.flip { direction: rtl; }
.show-block.flip > * { direction: ltr; }

.show-kicker {
  font-size: 11px; letter-spacing: .16em; color: var(--brand-1);
  font-weight: 700; margin: 0 0 8px;
}
.show-title { font-size: 24px; margin: 0 0 12px; font-weight: 800; }
.show-desc { margin: 0 0 14px; color: var(--text2); line-height: 1.75; font-size: 14.5px; }
.show-points {
  margin: 0; padding-left: 18px; color: var(--text2);
  font-size: 13.5px; line-height: 1.9;
}

.show-shot {
  border-radius: 16px;
  overflow: hidden;
  border: 1px solid var(--border);
  background: var(--bg-soft);
  box-shadow: 0 18px 48px rgba(0, 0, 0, .12);
}
.show-shot img {
  display: block;
  width: 100%;
  height: auto;
  vertical-align: middle;
}

.more-block { margin-top: 8px; }
.block-title { font-size: 20px; margin: 0 0 16px; }
.feat-grid {
  display: grid; grid-template-columns: repeat(3, 1fr); gap: 14px;
}
.feat-card {
  padding: 20px 18px; border-radius: 16px;
  background: var(--bg-soft); border: 1px solid var(--border);
}
.feat-icon { font-size: 24px; margin-bottom: 10px; }
.feat-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 8px; }
.feat-head h3 { font-size: 15px; margin: 0; font-weight: 700; }
.feat-tag {
  font-size: 11px; padding: 2px 8px; border-radius: 999px;
  background: color-mix(in srgb, var(--brand-1) 14%, transparent);
  color: var(--brand-1); border: 1px solid color-mix(in srgb, var(--brand-1) 30%, transparent);
}
.feat-card p { margin: 0; font-size: 13px; color: var(--text2); line-height: 1.7; }

.feat-block { margin-top: 40px; }
.block-list { margin: 0; padding-left: 18px; color: var(--text2); line-height: 1.9; }
.block-list b { color: var(--text1); }

.page-cta { display: flex; flex-wrap: wrap; gap: 12px; justify-content: center; margin-top: 48px; }
.btn {
  display: inline-flex; align-items: center; padding: 11px 22px;
  border-radius: 999px; text-decoration: none; font-size: 14px; font-weight: 600;
  border: 1px solid var(--border); color: var(--text1);
}
.btn.primary {
  background: linear-gradient(135deg, rgba(59,130,246,.3), rgba(37,99,235,.18));
  border-color: rgba(59,130,246,.55);
}
.btn.ghost { background: transparent; }

@media (max-width: 900px) {
  .show-block,
  .show-block.flip {
    grid-template-columns: 1fr;
    direction: ltr;
    gap: 18px;
    margin-bottom: 40px;
  }
  .feat-grid { grid-template-columns: 1fr; }
  .title { font-size: 28px; }
}
</style>
