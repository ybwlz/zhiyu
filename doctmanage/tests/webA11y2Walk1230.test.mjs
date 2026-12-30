// 网页大字体/键盘/弱网二走（2026-12-30）：390/1280 + 200% 缩放等效 195 宽
// 逐页走主页/广场/书房/消息/设置/商城/学习/AI 后成立的问题：
// ① 键盘 Tab 到主页搜索框、消息搜索框时焦点看不见（input outline:none
//    且外框无 :focus-within 环）；
// ② 多处触控小于 40：侧栏汉堡 34、广场页签高 37/搜索钮 38、书房收起钮 28/
//    文件夹菜单 31x24、消息返回 35x24/重新加载高 38、主页查看全部高 20、
//    广场作者名 36x21；
// ③ AI 弱网时主区仍写「已接入」、会话历史失败只藏在抽屉里，主区无明说无重试；
// ④ 书房笔记没加载出来时侧栏文件夹计数装 0（ aria 也报 0 篇）。
import fs from 'fs'
import assert from 'assert'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
let pass = 0
const t = (name, fn) => { try { fn(); pass++; console.log('ok -', name) } catch (e) { console.log('FAIL -', name, ':', e.message); process.exitCode = 1 } }

const learn = read('src/views/Learn.vue')
const square = read('src/views/NotesSquare.vue')
const study = read('src/views/Admin.vue')
const messages = read('src/views/Messages.vue')
const shell = read('src/shells/app/AppShell.vue')
const ai = read('src/components/AIAssistant.vue')

t('主页搜索框键盘焦点有可见环', () => {
  assert.match(learn, /\.dg-search:focus-within \{[^}]*outline: 2px solid/)
})
t('消息搜索框键盘焦点有可见环', () => {
  assert.match(messages, /\.msg-search:focus-within \{[^}]*outline: 2px solid/)
})
t('侧栏汉堡触控≥40', () => {
  assert.match(shell, /\.as-menu-btn \{[^}]*width: 40px; height: 40px;/)
})
t('广场页签与搜索钮触控≥40', () => {
  assert.match(square, /\.sq-tab \{[^}]*min-height: 40px;/)
  assert.match(square, /\.sq-search \{ flex: 0 0 40px; width: 40px; height: 40px;/)
})
t('广场作者名触控高≥40（头像行不增高）', () => {
  assert.match(square, /\.row-author-name \{[^}]*min-height: 40px;/)
})
t('书房收起钮与文件夹菜单触控≥40', () => {
  assert.match(study, /\.side-toggle \{[^}]*width: 40px; height: 40px;/)
  assert.match(study, /\.type-menu \{[^}]*min-width: 40px; min-height: 40px;/)
})
t('消息返回与重新加载触控≥40', () => {
  assert.match(messages, /\.head-back \{[^}]*min-width: 40px; min-height: 40px;/)
  assert.match(messages, /\.empty-go \{[^}]*min-height: 40px;/)
})
t('主页查看全部触控高≥40', () => {
  assert.match(learn, /button\.dg-link \{[^}]*min-height: 40px;/)
})
t('AI 弱网主区明说并可重试（不只藏抽屉）', () => {
  assert.match(ai, /v-if="sessionsError" class="ai-net-err"/)
  assert.match(ai, /ai-net-err[\s\S]{0,300}@click="syncFromServer"/)
})
t('书房加载失败侧栏计数不装 0', () => {
  assert.ok(study.includes("notesError && !myNotes.length ? '—' : f.count"), '计数仍装 0')
})

t('移动顶栏图标与书房文件夹行触控≥40', () => {
  assert.match(read('src/shells/mobile/MobileHeader.vue'), /\.mh-icon \{\n  position: relative;\n  width: 40px; height: 40px;/)
  assert.match(study, /\.side-type \{[^}]*min-height: 40px;/)
  assert.match(square, /\.sq-search \{\n  display: flex;[^}]*min-height: 40px;/)
})

console.log(`webA11y2Walk1230: ${pass} passed`)
