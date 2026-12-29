// 2026-12-29 网页桌面端放宽：阅读页三栏 + 一键沉浸 + 主要页内容列放宽一档
// yao 原话：电脑端阅读页正文只占半屏。1920 下旧版正文卡封顶 980、布局 1160。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'

const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
const reader = () => read('src/views/NoteReader.vue')

test('阅读页宽屏三栏：左目录 + 正文舒适列 + 右进度/页边注，正文不拉满', () => {
  const s = reader()
  assert.ok(s.includes('rd-rail-left') && s.includes('rd-rail-right'), '要有左右栏')
  assert.ok(s.includes('grid-template-columns: 220px minmax(0, 1fr) 260px'), '1440 三栏')
  assert.ok(s.includes('grid-template-columns: 280px minmax(0, 1fr) 320px'), '1760 三栏更宽')
  assert.ok(s.includes('.reader-card { max-width: 940px; }'), '1920 正文封顶 940，不拉满难读')
  assert.ok(!s.includes('.reader-layout { max-width: 1160px; }'), '旧半屏布局封顶要去掉')
  // 左栏目录与抽屉同一份 outline/高亮，右栏页边注与文末同一份数据与改删
  assert.ok(s.includes("v-for=\"h in outline\" :key=\"'rail-' + h.id\""), '左栏目录接现有 outline')
  assert.ok(s.includes('rd-rail-chapter') && s.includes('remainText'), '右栏接现有进度/剩余时间')
  assert.ok(s.includes("v-for=\"n in marginNotes\" :key=\"'rail-mn-' + n.id\""), '右栏页边注接现有 marginNotes')
  assert.ok(s.includes('.mn-inline { display: none; }'), '宽屏藏文末页边注，同一时刻只露一份')
  assert.ok(s.includes("els.find(e => e.getClientRects().length)"), '闪页边注要闪看得见的那份')
})

test('一键沉浸：隐上下栏与左右栏、卡八九成、顶部细进度、右下悬浮组、Esc 先退沉浸', () => {
  const s = reader()
  assert.ok(s.includes('const focusMode = ref(false)'), '沉浸状态')
  assert.ok(s.includes('@click="setFocus(true)"'), '工具栏要有沉浸入口')
  assert.ok(s.includes('width: min(88vw, 1680px)'), '沉浸正文卡八九成宽')
  assert.ok(s.includes('max-width: 1020px; margin-left: auto'), '沉浸字栏仍收窄不拉满')
  assert.ok(s.includes('rd-focus-progress'), '顶部细进度')
  assert.ok(s.includes('rd-focus-tools') && s.includes('scrollReaderTop') && s.includes('scrollReaderBottom'), '右下悬浮组目录/回顶/到底/退出')
  assert.ok(s.includes('if (focusMode.value) { setFocus(false); return }'), 'Esc 先退沉浸不直接离开阅读页')
  assert.ok(s.includes("classList.toggle('reader-focus'"), '沉浸藏全局导航/AI 球走专用类')
  assert.ok(!s.includes("classList.toggle('immersive'"), '不能借 body.immersive（会藏选区批注浮层）')
  const app = read('src/App.vue')
  assert.ok(app.includes('body.reader-focus .ai-assistant'), 'App 全局规则藏 AI 球')
})

test('其他页内容列放宽一档：token 三档 + box-page 页 + 广场/消息/书房', () => {
  const theme = read('src/design/theme.css')
  assert.ok(theme.includes('@media (min-width: 1440px)') && theme.includes('--content-narrow: 880px'), '1440 narrow 放宽（设置等）')
  assert.ok(theme.includes('@media (min-width: 1760px)') && theme.includes('--content-narrow: 960px'), '1760 narrow 再放宽')
  assert.ok(theme.includes('--content-full: 1680px'), '1760 full 放宽（广场）')
  for (const f of ['Questions', 'TaskCenter', 'Flashcards', 'Series', 'Achievements']) {
    const s = read(`src/views/${f}.vue`)
    assert.ok(s.includes('@media (min-width: 1760px) { .box-page { max-width:'), `${f} 宽屏放宽`)
  }
  assert.ok(read('src/views/NotesSquare.vue').includes('flex-basis: 1120px'), '广场信息流 840→1120')
  assert.ok(read('src/views/Messages.vue').includes('grid-template-columns: 360px 1px'), '消息列表列放宽')
  assert.ok(read('src/views/Messages.vue').includes('max-width: min(74%, 820px)'), '消息气泡封顶不拉满')
  assert.ok(read('src/views/Admin.vue').includes('minmax(132px, 168px)'), '书房书格封顶不被拉成大宽格')
  assert.ok(read('src/views/Learn.vue').includes('max-width: var(--content-wide)'), '首页随 token 放宽')
  assert.ok(read('src/views/Docs.vue').includes('max-width: var(--content-wide)'), '阅览室随 token 放宽')
})
