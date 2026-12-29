// 2026-12-29 网页提示统一出口守卫：提示走 utils/toast.js、确认走 utils/confirm.js，
// 不许别处直调 ElMessage / ElMessageBox（游客曾见网站式弹窗提示，防回潮）。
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
// 去掉注释行再查直调，注释里提名字不算
const codeOf = f => fs.readFileSync(f, 'utf8').split('\n')
  .filter(l => !/^\s*(\/\/|\/\*|\*)/.test(l)).join('\n')

t('ElMessage 直调全仓归零（utils/toast.js 唯一出口）', () => {
  const bad = srcFiles.filter(f => !f.endsWith('utils/toast.js'))
    .filter(f => /\bElMessage\s*[.(]/.test(codeOf(f)) ||
      /import\s*\{[^}]*\bElMessage\b[^}]*\}\s*from\s*['"]element-plus['"]/.test(codeOf(f)))
    .map(f => path.relative(root, f))
  assert.deepStrictEqual(bad, [], '仍有 ElMessage 直调: ' + bad.join(', '))
})

t('ElMessageBox 直调全仓归零（utils/confirm.js 唯一出口）', () => {
  const bad = srcFiles.filter(f => !f.endsWith('utils/confirm.js'))
    .filter(f => /\bElMessageBox\b/.test(codeOf(f)))
    .map(f => path.relative(root, f))
  assert.deepStrictEqual(bad, [], '仍有 ElMessageBox 直调: ' + bad.join(', '))
})

t('confirm.js 是小确认框统一出口（zhiyu-confirm + 默认按钮文案）', () => {
  const s = read('src/utils/confirm.js')
  assert(s.includes("customClass: 'zhiyu-confirm'"), '缺 zhiyu-confirm')
  assert(s.includes('export function confirmDialog'), '缺 confirmDialog')
  assert(s.includes('ElMessageBox.confirm'), '未走 ElMessageBox.confirm')
})

t('App.vue 有 zhiyu-confirm 小框样式（限宽不撑满屏）', () => {
  const s = read('src/App.vue')
  assert(/\.el-message-box\.zhiyu-confirm\s*\{[^}]*width:\s*min\(3[0-9]{2}px/.test(s), '缺小框限宽样式')
})

t('toast.js 四语义齐全且带 zhiyu-toast 样式类', () => {
  const s = read('src/utils/toast.js')
  for (const k of ['success', 'error', 'warning', 'info']) assert(s.includes(k + ':'), '缺 ' + k)
  assert(s.includes("customClass: 'zhiyu-toast'"))
})

console.log(`\n${pass} passed`)
