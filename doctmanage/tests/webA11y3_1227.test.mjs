import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync, readdirSync, statSync } from 'node:fs'
import { join, relative } from 'node:path'

// 网页无障碍长尾（2026-12-27）：可点 div/span 全站复扫 + AI 面板键盘。
// 口径：真动作必须键盘可达（role+tabindex+Enter/空格，或真 button）；
// 豁免只给「键盘已有等价路径」的：遮罩（内层弹窗挂 v-trap，Esc/关闭钮等价）、
// @click.stop 容器、正文委托点击（选字/点正文收栏）、与标题/名字钮重复的
// 头像/预览/图片点击区（同目的地已有真按钮，再加 Tab 位是重复）、热力点
// （90 个 Tab 位不可用，容器 role=img 给汇总标签）。

const SRC = new URL('../src/', import.meta.url).pathname
const read = (p) => readFileSync(join(SRC, p), 'utf8')

function vueFiles(dir = SRC) {
  const out = []
  for (const name of readdirSync(dir)) {
    const p = join(dir, name)
    if (statSync(p).isDirectory()) out.push(...vueFiles(p))
    else if (name.endsWith('.vue')) out.push(p)
  }
  return out
}

const TAG = /<(div|span|li|p|i|img|section|article|header|footer|td|tr|h[1-6])\b((?:[^>"']|"[^"]*"|'[^']*')*?)>/gs

// 豁免判定：返回原因或 null。attrs 为开标签属性串。
function exemptReason(file, attrs) {
  const cls = (attrs.match(/class="([^"]*)"/) || [])[1] || ''
  if (/@click\.stop(?![\w=])/.test(attrs) && !/@click\.stop=/.test(attrs)) return 'stop容器'
  if (/mask|rate-modal|g-modal|img-viewer|quote-overlay/.test(cls) || /avatar-view/.test(cls)) return '遮罩（内层须挂trap，另测）'
  if (/contenteditable/.test(attrs)) return '编辑区'
  if (/\b(reader-card|reader-md|heat-dot|st-dot)\b/.test(cls)) return '正文委托/热力点'
  if (/\b(f-avatar|ava|author-avatar|row-avatar-wrap|row-preview|row-imgs|post-content)\b/.test(cls)) return '与真按钮同目的地重复点击区'
  return null
}

test('全站可点非按钮元素：非豁免者必须 role+tabindex+Enter/空格齐全', () => {
  const bad = []
  let total = 0
  for (const file of vueFiles()) {
    const s = readFileSync(file, 'utf8')
    const t0 = s.search(/<template[^>]*>/)
    if (t0 < 0) continue
    const tpl = s.slice(t0, s.lastIndexOf('</template>'))
    for (const m of tpl.matchAll(TAG)) {
      const attrs = m[2]
      if (!attrs.includes('@click')) continue
      total++
      if (exemptReason(file, attrs)) continue
      const ok = /(^|\s):?role=/.test(attrs) && /(^|\s):?tabindex=/.test(attrs)
        && /@key(down|up)\.enter/.test(attrs) && /@keydown\.space/.test(attrs)
      if (!ok) bad.push(`${relative(SRC, file)} <${m[1]} ${attrs.replace(/\s+/g, ' ').slice(0, 110)}>`)
    }
  }
  assert.ok(total > 100, `复扫基数异常 total=${total}`)
  assert.deepEqual(bad, [], `键盘不可达的可点元素 ${bad.length} 处:\n` + bad.join('\n'))
})

test('遮罩内层弹窗/菜单挂 v-trap（Esc 关、焦点不丢背景、关后回触发处）', () => {
  const must = [
    ['views/Admin.vue', 3],        // 删文件夹/删除/收藏句子（重命名/移动已改页内面板，2026-12-29）
    ['views/AdminPanel.vue', 2],   // 预览/确认（输入/选用户/发币/权限已改页内，2026-12-29 第三刀）
    ['views/NoteReader.vue', 4],   // 附件预览/评分/删批注/删评论（+大纲/更多菜单另计）
    ['views/Profile.vue', 1],      // 换背景
    ['views/Docs.vue', 1],         // 添加到阅览室
    ['views/Login.vue', 1],        // 条款
    ['views/StudyBatch.vue', 1],   // 确认
    ['components/WindowControls.vue', 1],
    ['views/Questions.vue', 1],    // 原文依据浮窗
  ]
  for (const [file, n] of must) {
    const s = read(file)
    const traps = (s.match(/v-trap(?![\w.-])/g) || []).length
    assert.ok(traps >= n, `${file} v-trap=${traps} < ${n}`)
  }
  // 菜单类：右键/更多菜单 Tab 关、Esc 回焦点
  assert.ok((read('views/Admin.vue').match(/v-trap\.menu/g) || []).length >= 2, 'Admin 右键菜单未挂 trap.menu')
  assert.ok(read('views/DraftBox.vue').includes('v-trap.menu'), 'DraftBox 更多菜单未挂')
  assert.ok(read('views/AdminPanel.vue').includes('v-trap.menu'), 'AdminPanel 更多菜单未挂')
  assert.ok(read('views/NoteReader.vue').includes('v-trap.menu'), 'NoteReader 更多/表情菜单未挂')
})

test('图标钮/符号钮有名字，行内操作钮名字带对象名', () => {
  const checks = [
    ['components/BookmarksPanel.vue', /bm-del[^>]*:aria-label=/],
    ['views/Docs.vue', /desk-out[^>]*:aria-label="[^"]*d\.title/],
    ['views/Settings.vue', /class="switch"[^>]*role="switch"[^>]*:aria-checked=/],
    ['views/AdminPanel.vue', /modal-close"[^>]*:aria-label="\$t\('关闭'\)"/],
    ['views/AdminPanel.vue', /banUser\(u\)"[^>]*:aria-label=|:aria-label="[^"]*"[^>]*banUser\(u\)/],
    ['views/AdminPanel.vue', /delDoc\(d\)"[^>]*:aria-label=|:aria-label="[^"]*"[^>]*delDoc\(d\)/],
    ['views/Friends.vue', /:aria-label="\$t\('给\{a\}发消息', \{ a: \(u\.nickname/],
    ['views/Messages.vue', /g-remove"[^>]*:aria-label="[^"]*m\.nickname/],
    ['views/NoteReader.vue', /rd-ol-x"[^>]*:aria-label="\$t\('关闭目录'\)"/],
    ['views/NoteReader.vue', /att-preview-x"[^>]*:aria-label="\$t\('关闭附件预览'\)"/],
  ]
  for (const [file, re] of checks) assert.match(read(file), re, `${file} 缺 ${re}`)
  // 全站纯符号按钮（✕/···）必须有 aria-label
  const bad = []
  for (const file of vueFiles()) {
    const s = readFileSync(file, 'utf8')
    for (const m of s.matchAll(/<button\b((?:[^>"']|"[^"]*"|'[^']*')*?)>([✕×···›‹←→]+)<\/button>/g)) {
      if (!m[1].includes('aria-label')) bad.push(`${relative(SRC, file)} ${m[0].slice(0, 90)}`)
    }
  }
  assert.deepEqual(bad, [], '无名符号钮:\n' + bad.join('\n'))
})

test('AI 助手面板键盘：Esc 关并回 AI 球、打开焦点进输入框、流式礼貌播报', () => {
  const ai = read('components/AIAssistant.vue')
  assert.match(ai, /@keydown\.esc/, '面板无 Esc 处理')
  assert.match(ai, /ref="inputRef"/, '输入框无 ref 无法落焦点')
  assert.match(ai, /inputRef\.value\?\.focus/, '打开未把焦点进输入框')
  assert.match(ai, /aria-live="polite"/, '无礼貌播报区')
  assert.match(ai, /AI 回答完成|回答已生成/, '完成播报文案缺失')
  assert.doesNotMatch(ai, /class="ai-messages"[^>]*aria-live/, '消息流整区 aria-live 会逐字刷屏')
  assert.match(ai, /:aria-label="\$t\('关闭 AI 助手'\)"/, '关闭钮无名')
  assert.match(ai, /class="ai-input"[^>]*aria-label=|aria-label="[^"]*"[^>]*class="ai-input"/, '输入框无名')
  assert.match(ai, /:aria-label="\$t\('删除会话《'\) \+ s\.title/, '删会话钮名字不带对象')
  assert.match(ai, /role="complementary"|role="dialog"/, '面板无地标角色')
  // 发送/停止/存笔记是真 button（键盘可达），存笔记走 actions 真按钮
  assert.match(ai, /<button v-if="thinking" class="ai-send ai-stop" type="button"/)
  assert.match(ai, /<button v-else class="ai-send" type="button"/)
})

test('学习/管理列表行键盘打开（Learn/Docs/Admin 文件夹/AdminPanel 通知全文）', () => {
  assert.match(read('views/Learn.vue'), /dg-row"[^>]*tabindex="0"|tabindex="0"[^>]*dg-row/)
  assert.match(read('views/Docs.vue'), /desk-row"[^>]*tabindex="0"|tabindex="0"[^>]*desk-row/)
  assert.match(read('views/Admin.vue'), /side-type"[\s\S]{0,400}tabindex="0"/)
  assert.match(read('views/AdminPanel.vue'), /noticeExpand[\s\S]{0,200}tabindex="0"|tabindex="0"[\s\S]{0,200}noticeExpand/)
  assert.match(read('views/AdminPanel.vue'), /:aria-expanded="noticeExpand === h\.id"/)
})
