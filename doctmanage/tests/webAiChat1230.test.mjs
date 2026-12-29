// 2026-12-30 网页 AI 助手复走：
// ① 依据/草稿卡刷新后不能丢：后端 citations 已落库，但前端
//    serverMessages 没送、loadSessionDetail 没接，依据行重开即消失；
//    草稿卡同理（只剩一句收尾，存为笔记无从点）。
// ② 文件卡「复制」/导出对话要带草稿全文，不是只复制收尾句。
// ③ 输入框多行：长问题能换行看全，Shift+Enter 换行、Enter 发送，
//    中文输入法选词回车不误发。
// ④ 思考识别不许吃正文：「根据你的笔记…」是正常回答开头，
//    不能被挪进折叠的思考区藏起来。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
const a = read('src/components/AIAssistant.vue')

test('依据与草稿随会话同步：发送带 citations/draft，重开恢复', () => {
  assert.match(a, /citations:\s*m\.citations/, 'serverMessages 带原始引用（含 quote，后端才验得过）')
  assert.match(a, /draft:\s*m\.draft/, 'serverMessages 带草稿卡')
  assert.match(a, /assistantMsg\.citations\s*=\s*citeNotes/, '流结束保留原始引用')
  assert.match(a, /cites:\s*citationLine\(m\.citations\)/, '重开会话恢复依据行')
  assert.match(a, /draft:\s*m\.draft/, '重开会话恢复草稿卡')
  assert.ok(a.includes("type: 'save-note'") && /m\.draft \? \[\{ type: 'save-note'/.test(a),
    '重开后草稿卡仍可存为笔记')
})

test('文件卡复制与导出带草稿全文', () => {
  assert.match(a, /const copyMsg[\s\S]{0,200}draftContent\(m\)/, '复制文件卡复制全文')
  assert.match(a, /stripMeta\(m\.draft \? m\.draft\.content/, '导出对话带草稿全文')
})

test('输入框多行 + 输入法回车不误发', () => {
  assert.match(a, /<textarea[\s\S]{0,300}class="ai-input"/, '输入框是 textarea')
  assert.ok(a.includes('@keydown.enter'), 'Enter 处理在 keydown')
  assert.ok(a.includes('isComposing'), '输入法组词中回车不发送')
  assert.ok(a.includes('shiftKey'), 'Shift+Enter 换行不发送')
})

test('思考识别不吃「根据…」正文开头', () => {
  const m = a.match(/const thinkRe = \/(.+?)\/m/)
  assert.ok(m, 'thinkRe 在')
  assert.ok(!m[1].includes('根据'), '「根据」开头是正文，不挪进思考区')
  assert.ok(!m[1].includes('需要'), '「需要」开头是正文')
})
