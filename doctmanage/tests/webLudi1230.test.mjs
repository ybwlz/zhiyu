// 2026-12-30 质感五细节：微对比分层/无纯黑/深色字重细一档/流式水墨/等宽数字/动效性格
import fs from 'fs'
import assert from 'assert'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
let pass = 0
const t = (name, fn) => { try { fn(); pass++; console.log('ok -', name) } catch (e) { console.log('FAIL -', name, ':', e.message); process.exitCode = 1 } }
const theme = read('src/design/theme.css')
const walk = (d) => fs.readdirSync(new URL('../' + d, import.meta.url), { withFileTypes: true })
  .flatMap(e => e.isDirectory() ? walk(d + '/' + e.name) : [d + '/' + e.name])
const srcFiles = walk('src').filter(f => /\.(vue|css)$/.test(f))

t('全站无纯黑 #000/#000000', () => {
  for (const f of srcFiles) assert.ok(!/#000\b|#000000\b/.test(read(f)), f)
})
t('墨白页底微灰、卡面纯白靠色阶分层，边框极淡', () => {
  assert.ok(theme.includes('--bg: #f6f6f7'))
  assert.ok(theme.includes('--card-bg: #ffffff'))
  assert.ok(theme.includes('--border: rgba(26, 26, 28, .055)'))
  assert.ok(theme.includes('--border: rgba(245, 245, 247, .075)')) // 玄黑
})
t('字重四档变量 + 深色细一档', () => {
  for (const v of ['--fw-semi: 600', '--fw-bold: 700', '--fw-xbold: 800']) assert.ok(theme.includes(v), v)
  const dark = theme.slice(theme.indexOf('深色字重细一档'))
  for (const v of ['--fw-semi: 500', '--fw-bold: 600', '--fw-xbold: 700', '--fw-black: 800']) assert.ok(dark.includes(v), v)
  // 组件里不再写死 600/700/800/900 字重（fonts.css 字面描述除外）
  for (const f of srcFiles) {
    if (f.endsWith('fonts.css')) continue
    assert.ok(!/font-weight: ?(600|700|800|900)\b/.test(read(f)), f)
  }
})
t('等宽数字全站 + 表格', () => {
  assert.ok(theme.includes('font-variant-numeric: tabular-nums'))
  assert.ok(theme.includes('.el-table .cell'))
})
t('动效性格：回弹曲线/点按/点赞Q弹/网格展开/拖拽跟手', () => {
  assert.ok(theme.includes('--ease-spring: cubic-bezier(.34, 1.56, .64, 1)'))
  assert.ok(theme.includes('--ease-out: cubic-bezier(.22, 1, .36, 1)'))
  assert.ok(theme.includes('button:not(:disabled):active'))
  assert.ok(theme.includes('@keyframes zy-pop'))
  assert.ok(theme.includes('grid-template-rows: 0fr'))
  assert.ok(read('src/components/ToolBall.vue').includes('.tball.dragging { transition: none'))
})
t('AI 流式水墨晕染渐显（分块+blur）', () => {
  const ai = read('src/components/AIAssistant.vue')
  assert.ok(ai.includes('inkChunks'))
  assert.ok(ai.includes('@keyframes ai-ink-in'))
  assert.ok(ai.includes('filter: blur(5px)'))
  assert.ok(read('src/views/NoteReader.vue').includes('summary-body.streaming'))
})
t('行内图标基线对齐 + 骨架/空态兜底', () => {
  assert.ok(theme.includes('.app-ic { vertical-align: -0.14em; }'))
  assert.ok(theme.includes('.zy-skeleton'))
  assert.ok(theme.includes('.el-empty__description'))
})
console.log(pass + ' passed')
