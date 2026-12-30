// 2026-12-30 网页阅读器二走（长文真路径 390/1280/玄黑 mock 实测）：
// ① 点评分星/评论文字误切上下栏（单击只认正文）② 切栏正文跳 40px（padding 恒定）
// ③ 代码复制连点语言标签卡死「已复制」④ 评论/总结里的图点不开大图
// ⑤ 游客也往云端发阅读进度、拖进度松手存旧百分比、读完还说「即将读完」
// ⑥ 大图加载失败只剩黑屏；排版改字号后大纲锚点过期指错章
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
const s = () => read('src/views/NoteReader.vue')

test('单击只认正文：评分星/评论/作者区点击不切上下栏，代码块内点击不切', () => {
  const v = s()
  const tap = v.slice(v.indexOf('const onReaderTap'), v.indexOf('// 全局 AI 助手'))
  assert.ok(tap.includes("closest('.reader-md')"), '只有点在正文区才切换上下栏')
  assert.ok(tap.includes('.code-block-wrapper'), '代码块（复制/语言标签/选代码）点击不切栏')
})

test('切上下栏正文不跳：顶部留白恒定，不随工具栏显隐增减', () => {
  const v = s()
  assert.ok(!/\.reader-page\.has-toolbar \{ padding-top:/.test(v), '不能靠 has-toolbar 改 padding-top（中途切栏正文跳 40px 丢位置）')
  assert.ok(/\.reader-page \{[^}]*padding: calc\(68px/.test(v), '阅读页顶部恒定留工具栏高')
})

test('代码复制连点不卡死已复制，复制按钮有名字', () => {
  const v = s()
  assert.ok(v.includes('label.dataset.lang'), '原语言存 dataset，连点不把「已复制」当原语言恢复')
  assert.ok(v.includes('clearTimeout(label._copyTimer)'), '连点先清旧定时器')
  assert.ok(v.includes('copy-code-btn" aria-label="${tr(\'复制代码\')}"'), '复制按钮 aria-label')
})

test('评论与 AI 总结里的图片也能点开大图', () => {
  const v = s()
  assert.ok(v.includes("closest('.c-content, .summary-body')"), '评论/总结图片文档委托点击放大')
  assert.ok(/\.c-content :deep\(img\) \{[^}]*cursor: zoom-in/.test(v), '评论图 cursor 提示可点')
})

test('进度保存：游客不发云端、拖动松手按新位置存、读完明说已读完', () => {
  const v = s()
  const save = v.slice(v.indexOf('const saveProgress ='), v.indexOf('let saveTimer'))
  assert.ok(save.includes('auth.isLogin'), '云端同步只在登录时发，游客不每 3 秒打 401')
  assert.ok(/const onTrackUp = \(\) => \{[^}]*onScrollProgress\(\)[^}]*saveProgress\(\)/.test(v), '拖进度松手先按新滚动位置算百分比再存')
  assert.ok(v.includes('已读完正文') || v.includes('本章已读完'), '100% 时不再说即将读完')
})

test('大图坏图有话说、换图重置缩放；改排版/窗口尺寸后大纲锚点重采', () => {
  const iv = read('src/components/ImageViewer.vue')
  assert.ok(iv.includes('@error') && iv.includes('图片加载失败'), '大图加载失败明说，不只剩黑屏')
  assert.ok(/url\(\) \{ this\.reset\(\)/.test(iv) || /url\(v\)/.test(iv), '换一张图重置缩放平移')
  const v = s()
  assert.ok(v.includes("addEventListener('resize'"), '窗口尺寸变化重采大纲')
  assert.ok(/watch\(\(\) => \[typeset\.value\.fs/.test(v), '改字号/行距/字体后重采大纲，目录高亮不指错章')
})

test('守卫：进度只算正文/上下栏不随滚动/评分不弹窗/批注标记仍在', () => {
  const v = s()
  assert.ok(v.includes('bodyProgressPct') && v.includes('ann-mark'))
  assert.ok(!v.includes('barsAutoHidden'))
  assert.ok(/v-if="rateOpen" class="rate-panel"/.test(v))
})
