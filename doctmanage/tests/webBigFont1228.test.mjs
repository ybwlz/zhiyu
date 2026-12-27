// 网页大字体/横屏/窄窗深走（2026-12-28）：真实本地后端播种账号逐页量
// 150%/200% 根字号、844x390 横屏、320 窄窗、200% 缩放等效 195 宽。
// 成立才修的三处（其余页无横滚、弹窗不出屏，截图 ~/workspace/tmp/web-bigfont-shots/）：
// ① 管理员仪表盘 trend-card 被 dash-row 的 nowrap 日期撑到 353px，
//    320 窄窗与 390+200% 字号下整页横滚（grid 列 min-content 不收缩）；
// ② 阅读页上一篇/下一篇 pn-title nowrap 长标题把 flex 项撑到 585px 被裁；
// ③ 200% 缩放等效 195 宽：主页搜索行头像被裁、商城签到钮被裁、
//    阅读工具栏动作区被裁。
import fs from 'fs'
import assert from 'assert'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
let pass = 0
const t = (name, fn) => { try { fn(); pass++; console.log('ok -', name) } catch (e) { console.log('FAIL -', name, ':', e.message); process.exitCode = 1 } }

const admin = read('src/views/AdminPanel.vue')
const reader = read('src/views/NoteReader.vue')
const learn = read('src/views/Learn.vue')
const mall = read('src/views/Mall.vue')

t('管理员仪表盘网格列可收缩到 0（不被 nowrap 内容撑出横滚）', () => {
  assert.match(admin, /\.dash-bottom \{[^}]*grid-template-columns: minmax\(0, 1fr\) minmax\(0, 1fr\)/)
  assert.match(admin, /\.chart-pair \{[^}]*grid-template-columns: minmax\(0, 1\.6fr\) minmax\(0, 1fr\)/)
  assert.match(admin, /@media \(max-width: 900px\) \{[\s\S]*?\.dash-bottom \{ grid-template-columns: minmax\(0, 1fr\); \}/)
  assert.match(admin, /\.trend-card, \.audit-card \{[^}]*min-width: 0;/)
})

t('管理员最新注册/笔记行长名省略、日期不顶出卡片', () => {
  assert.match(admin, /\.dr-name \{[^}]*overflow: hidden;[^}]*text-overflow: ellipsis;[^}]*white-space: nowrap;/)
  assert.match(admin, /\.dash-row \{[^}]*min-width: 0;/)
})

t('阅读页上一篇/下一篇长标题省略不撑破', () => {
  assert.match(reader, /\.pn-item \{[^}]*min-width: 0;/)
  assert.match(reader, /\.pn-title \{[^}]*max-width: 100%;/)
})

t('阅读工具栏动作区窄窗可收缩横滑不被裁', () => {
  assert.match(reader, /\.rd-tb-acts \{[^}]*flex: 1 1 auto;/)
})

t('主页搜索行极窄时搜索框收缩、头像不被裁', () => {
  assert.match(learn, /\.dg-head-right \{[^}]*min-width: 0;/)
  assert.match(learn, /@media \(max-width: 560px\) \{[\s\S]*?\.dg-search \{[^}]*min-width: 44px;/)
})

t('商城余额卡极窄时签到钮换行不被裁', () => {
  assert.match(mall, /@media \(max-width: 640px\) \{[\s\S]*?\.balance-main \{ flex-wrap: wrap; \}/)
})

t('管理员最新笔记行作者+日期可省略不撑卡', () => {
  assert.match(admin, /\.dash-row \.ap-meta \{[^}]*min-width: 0;[^}]*overflow: hidden;[^}]*text-overflow: ellipsis;/)
})

t('主页极窄（≤300）顶栏圆钮收小一号', () => {
  assert.match(learn, /@media \(max-width: 300px\) \{[\s\S]*?\.dg-ai, \.dg-bell, \.dg-avatar \{ width: 36px; height: 36px; \}/)
})

console.log(`webBigFont1228: ${pass} passed`)
