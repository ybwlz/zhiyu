// 2026-12-26 网页版 ElMessage 直调清理 + 管理后台第二刀回归测试
// 规矩：全站提示统一走 utils/toast.js（去重+主题样式），不许再直接调 ElMessage；
// 确认框自 2026-12-29 起统一走 utils/confirm.js 小确认框，守卫见 webToastConfirmGuard1229。
import fs from 'fs'
import path from 'path'
import assert from 'assert'
const root = new URL('../src/', import.meta.url).pathname
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
let pass = 0
const t = (name, fn) => { try { fn(); pass++; console.log('ok -', name) } catch (e) { console.log('FAIL -', name, ':', e.message); process.exitCode = 1 } }

function walk(dir) {
  return fs.readdirSync(dir, { withFileTypes: true }).flatMap(e =>
    e.isDirectory() ? walk(path.join(dir, e.name)) : [path.join(dir, e.name)])
}
const srcFiles = walk(root).filter(f => /\.(vue|js)$/.test(f))

t('ElMessage 直调全仓归零（toast.js 本身除外，ElMessageBox 确认弹窗不算）', () => {
  const bad = []
  for (const f of srcFiles) {
    if (f.endsWith('utils/toast.js')) continue
    const s = fs.readFileSync(f, 'utf8')
    // 直调形态：ElMessage. / ElMessage( / import { ElMessage }（\b 排除 ElMessageBox）
    if (/\bElMessage\s*[.(]/.test(s) || /import\s*\{[^}]*\bElMessage\b[^}]*\}\s*from\s*['"]element-plus['"]/.test(s)) {
      bad.push(path.relative(root, f))
    }
  }
  assert.deepStrictEqual(bad, [], '仍有直调文件: ' + bad.join(', '))
})

t('toast.js 仍是唯一 ElMessage 出口且四语义齐全', () => {
  const s = read('src/utils/toast.js')
  for (const k of ['success', 'error', 'warning', 'info']) assert(s.includes(k + ':'), '缺 ' + k)
  assert(s.includes("customClass: 'zhiyu-toast'"))
})

const ap = read('src/views/AdminPanel.vue')
t('仪表盘不再有与统计卡重复的数据分布饼图', () => {
  assert(!ap.includes('> 数据分布') && !ap.includes('PieChart'), '饼图还在')
  assert(!ap.includes('pieRef'), 'pieRef 还在')
})
t('两张近7天图合并为一张可切换（增长/互动数据都不丢）', () => {
  assert(ap.includes('chartTab'), '无切换状态')
  for (const name of ['新增用户', '新增笔记', 'AI 使用次数', '新增评论', '新增点赞', '新增收藏'])
    assert(ap.includes(name), '丢了系列 ' + name)
  assert.strictEqual((ap.match(/echarts\.init/g) || []).length, 1, '应只剩一个图表实例')
})
t('侧栏超宽屏跟随内容居中（不再贴视口左边缘）', () => {
  assert(/\.ap-side\s*\{[^}]*left:\s*max\(/.test(ap), 'ap-side left 未做居中定位')
})
t('操作列固定在右侧且按钮不换行挤爆行高', () => {
  assert(/\.ops\s*\{[^}]*flex-wrap:\s*nowrap/.test(ap), 'ops 仍会换行')
  assert(/td\.ops[^{]*\{[^}]*position:\s*sticky/.test(ap), '操作列未固定')
})
t('玄黑下主按钮不再白字压浅金（对比度）', () => {
  assert(ap.includes('html[data-theme="black"] .ap-btn'), '缺玄黑 ap-btn 文字色覆盖')
})
t('状态/标签色走 color-mix 随主题明暗（不写死只适合浅色的色）', () => {
  assert(!/\.st-ok\s*\{\s*color:\s*#16a34a/.test(ap), 'st-ok 仍写死深绿')
  assert(!ap.includes('style="color:#2f7d6d"'), '知屿币 +delta 仍内联写死色')
})

console.log(`\n${pass} passed`)
