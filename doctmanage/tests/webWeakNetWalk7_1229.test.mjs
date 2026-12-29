// 网页弱网/大字体/键盘复走（2026-12-29）：
// ① 断网细条承诺「恢复后会自动刷新」，但通知/合集/草稿箱/回收站/成就/动态
//    只听回前台（visibilitychange），人停在页面上断网→恢复不会刷新；
// ② 排行榜 api.get('/api/rankings') 与 baseURL '/api' 叠成 /api/api/rankings 恒 404；
// ③ AI 长文整页 / PDF 预览 / 编辑器五个整页子页（含代码块页） aria-modal 却无 v-trap：
//    Tab 跑到背景、焦点不回触发处（Esc 另有处理的不算过关）。
import fs from 'fs'
import assert from 'assert'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
let pass = 0
const t = (name, fn) => { try { fn(); pass++; console.log('ok -', name) } catch (e) { console.log('FAIL -', name, ':', e.message); process.exitCode = 1 } }

for (const v of ['Notifications', 'Series', 'DraftBox', 'RecycleBin', 'Achievements', 'Activity']) {
  t(`${v} 断网恢复自动刷新（听 zhiyu:net-recovered 或 onNetRecovered）`, () => {
    const s = read(`src/views/${v}.vue`)
    assert.ok(/zhiyu:net-recovered|onNetRecovered/.test(s), '没接恢复广播')
  })
}

t('排行榜请求不双写 /api 前缀', () => {
  const s = read('src/views/Rankings.vue')
  assert.ok(!s.includes("api.get('/api/rankings'"), '仍是 /api/api/rankings')
  assert.ok(s.includes("api.get('/rankings'"), '应为 /rankings')
})

t('AI 长文整页有焦点陷阱', () => {
  assert.match(read('src/components/AIAssistant.vue'), /class="ai-doc-page"[^>]*v-trap/)
})
t('PDF 预览有焦点陷阱', () => {
  assert.match(read('src/components/PdfPreview.vue'), /class="pdf-preview"[^>]*v-trap/)
})
t('编辑器五个整页子页（含代码块页）都有焦点陷阱', () => {
  const s = read('src/views/EditNote.vue')
  const subs = s.match(/class="subpage"[^>]*>/g) || []
  assert.equal(subs.length, 5)
  for (const x of subs) assert.ok(x.includes('v-trap'), x)
})

t('焦点掉回 body 时 Esc/Tab 仍归最上层浮层（监听挂 document + 浮层栈）', () => {
  const s = read('src/utils/focusTrap.js')
  assert.ok(s.includes("document.addEventListener('keydown', el._trapKey)"))
  assert.ok(s.includes('trapStack'))
})

console.log(`webWeakNetWalk7: ${pass} passed`)
