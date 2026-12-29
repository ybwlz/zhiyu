// 2026-12-30 网页 AI 助手二走：
// ① 网页没有模型选择入口（后端 /api/ai/settings 早有，网页没接）：
//    整页选模型/联网/自带密钥，设置页与 AI 面板都能进。
// ② 重命名没点开过的会话会冲掉服务端消息：列表里的会话 messages=[]，
//    rename 把空数组全量 PUT 回去，后端 DELETE 后重插=清空。改名只送标题。
// ③ 就题问 AI 带 ?ask= 进来：长问题预填后输入框要长高看得全；
//    输入框里已有字时新 ask 不能被悄悄吞掉。
// ④ 带图提问点「重新生成」要把图一起重发，不能瞎答。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
const a = read('src/components/AIAssistant.vue')

test('AI 设置整页：选模型/联网/自带密钥，入口齐', () => {
  const page = read('src/views/AiSettings.vue')
  assert.match(page, /\/ai\/settings/, '读后端 AI 设置')
  assert.match(page, /model_id/, '能选模型')
  assert.match(page, /web_search_enabled/, '联网开关')
  assert.match(page, /\/ai\/settings\/byok/, '自带密钥')
  assert.ok(!page.includes('ElMessage'), '不用 ElMessage')
  const router = read('src/router/index.js')
  assert.match(router, /\/zhiyu\/ai-settings/, '有整页路由')
  const settings = read('src/views/Settings.vue')
  assert.match(settings, /ai-settings/, '设置页有入口')
  assert.match(a, /ai-settings/, 'AI 面板里也能进')
})

test('重命名只送标题，不冲消息', () => {
  const m = a.match(/const renameSession[\s\S]{0,900}?\n}/)
  assert.ok(m, 'renameSession 在')
  assert.ok(!m[0].includes('serverMessages'), '改名不带 messages 全量替换')
  assert.match(m[0], /api\.put\('\/ai\/sessions\/' \+ s\.id, \{ title \}\)/, '只送 title')
})

test('ask 预填长高 + 新 ask 不被吞', () => {
  assert.match(a, /applyAsk/, '统一 applyAsk')
  assert.match(a, /applyAsk[\s\S]{0,300}growInput/, '预填后长高看得全')
  assert.ok(!a.includes('&& !input.value'), '已有字时新 ask 不静默丢弃')
})

test('重新生成带图重发', () => {
  const m = a.match(/const regenerate[\s\S]{0,600}?\n}/)
  assert.ok(m)
  assert.match(m[0], /askQuestion\(q,/, '把原图一起传给 askQuestion')
})
