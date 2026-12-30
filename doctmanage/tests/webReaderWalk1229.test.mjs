// 2026-12-29 网页阅读器复走：上下栏只单击正文切换（不随滚动藏/现）、
// 评分填表不弹窗（页内展开）、390 底栏轨道不被挤没、分隔线左粗右细、
// 代码复制有反馈且失败不静默、读完剩余分钟归零。已好的加守卫。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
const s = () => read('src/views/NoteReader.vue')

test('上下栏只单击正文切换：滚动不自动藏/现，底栏跟工具栏同显同隐', () => {
  const v = s()
  assert.ok(!v.includes('barsAutoHidden'), '不能再有滚动自动隐藏上下栏（yao 定案：只有单击正文切换）')
  assert.ok(/<footer v-if="doc && toolbarVisible && !focusMode"/.test(v), '底栏跟工具栏同显同隐')
  assert.ok(/<div v-if="doc && !toolbarVisible && !focusMode" class="reading-bar-bottom"/.test(v), '栏收起时只剩贴底进度细线')
  const onScroll = v.slice(v.indexOf('const onScroll ='), v.indexOf('const outlineWatch'))
  assert.ok(!/toolbarVisible\.value\s*=/.test(onScroll), '滚动处理不能改工具栏显隐')
})

test('评分是填表：页内展开不弹窗（删除确认小弹窗保留）', () => {
  const v = s()
  assert.ok(!v.includes('rate-modal') || !/v-if="rateOpen" class="rate-modal"/.test(v), '评分不能用大弹窗')
  assert.ok(/v-if="rateOpen" class="rate-panel"/.test(v), '评分表单页内展开')
  assert.ok(v.includes('删除评论') && v.includes('rate-dialog'), '一句话删除确认仍可小弹窗')
})

test('390 底栏：轨道有最小宽，章节名截断不挤没进度条', () => {
  const v = s()
  assert.ok(/\.rd-bb-track \{[^}]*min-width:/.test(v), '进度轨道要有 min-width')
  assert.ok(/\.rd-bb-chapter \{[^}]*max-width:/.test(v), '章节名要限宽截断')
  assert.ok(/@media \(max-width: 560px\)[\s\S]*?\.rd-bb-remain/.test(v), '窄屏剩余分钟要收进次行或隐藏，不能挤轨道')
})

test('分隔线左粗向右渐细 + 图片可点放大提示', () => {
  const v = s()
  assert.ok(/:deep\(hr\) \{[^}]*linear-gradient\(90deg/.test(v), 'hr 要左粗右细渐变')
  assert.ok(/:deep\(img\) \{[^}]*cursor: zoom-in/.test(v), '图片 cursor zoom-in 提示可点开')
})

test('代码复制：点语言标签有已复制反馈，剪贴板失败不静默', () => {
  const v = s()
  assert.ok(v.includes("textContent = '已复制'") || v.includes('已复制'), '复制成功要在语言标签上反馈')
  assert.ok(v.includes('复制失败，长按代码手动复制'), '复制失败要明说')
})

test('图片查看器盖过上下栏，底部提示不叠字', () => {
  const v = read('src/components/ImageViewer.vue')
  assert.ok(/\.img-viewer \{[^}]*z-index: 2000/.test(v))
})

test('守卫：进度只算正文/剩余分钟/系列上下篇/AI总结流式/游客唤登录文案不串话', () => {
  const v = s()
  assert.ok(v.includes('bodyProgressPct') && !v.includes('document.documentElement.scrollHeight - window.innerHeight'))
  assert.ok(v.includes('本章还剩约') && v.includes('/series/by-doc/'))
  assert.ok(v.includes('stream: true') && v.includes('summary.value += obj.delta'), 'AI 总结流式逐句蹦')
  assert.ok(v.includes("commentText.value.trim() ? tr('请先登录，写的内容已存好"), '游客唤登录按有没有写评论分文案')
  assert.ok(/readProgress\.value >= 100/.test(v), '读到正文结尾剩余分钟归零，不再显还剩几分钟')
})
