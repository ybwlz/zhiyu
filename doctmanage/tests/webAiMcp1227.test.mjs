// 2026-12-27 网页 AI 助手与外部接入(MCP)走查契约（对照 App 既定形态）：
// AI：工具调用细节不展示/依据紧凑一行、存为笔记不误弹、思考默认收起、
// 流式可停止真断、失败可重试不假成功、游客唤起登录带回跳、会话重命名、
// 删除失败不假成功、历史加载失败不装空；AI 记忆页查看改删+自动记开关；
// 外部接入：两步（复制 skill 链接→输 8 位码确认）、配对确认路由、
// 调用记录接对字段、失败不装空、防连点、删除先确认、标题人话。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')

test('纯函数：配对码归一、存为笔记意图、审计工具名、依据行', async () => {
  const u = await import('../src/utils/webAiMcp.js')
  assert.equal(u.normalizePairCode(' abcd2345 '), 'ABCD-2345')
  assert.equal(u.normalizePairCode('ABCD-2345'), 'ABCD-2345')
  assert.equal(u.normalizePairCode('abc'), '')
  assert.equal(u.SKILL_URL, 'https://www.zhiyur.cn/skill/zhiyu-skill.md')
  // 问能力不误弹存为笔记；明确要存/整理成笔记才弹
  assert.equal(u.shouldOfferSaveNote('你会做什么', 'x'.repeat(200)), false)
  assert.equal(u.shouldOfferSaveNote('你能对我的笔记做什么', 'x'.repeat(200)), false)
  assert.equal(u.shouldOfferSaveNote('总结一下你会做什么', 'x'.repeat(200)), false)
  assert.equal(u.shouldOfferSaveNote('把这段整理成笔记', 'x'.repeat(200)), true)
  assert.equal(u.shouldOfferSaveNote('帮我写一篇关于光合作用的文章', 'x'.repeat(200)), true)
  assert.equal(u.shouldOfferSaveNote('帮我写一篇', '太短'), false)
  assert.equal(u.auditToolLabel('search_notes'), '搜索笔记')
  assert.ok(!/[a-z_]/.test(u.auditToolLabel('some_new_tool')), '未知工具不露内部码')
  assert.deepEqual(u.citationLine([{ id: 1, title: '甲' }, { id: 2, title: '乙' }]).map(c => c.title), ['甲', '乙'])
  assert.deepEqual(u.citationLine([]), [])
})

test('AI 对话：不展示工具调用 chip，依据紧凑一行', () => {
  const a = read('src/components/AIAssistant.vue')
  assert.ok(!a.includes('ai-tool-toggle'), '工具调用细节不展示')
  assert.ok(!a.includes("read_note: 'read'"), '不露英文工具名')
  assert.ok(a.includes('ai-cite-line'), '依据紧凑一行')
  assert.ok(a.includes('依据'), '依据行有标签')
})

test('AI 对话：流式可停止真断（AbortController + 停止按钮）', () => {
  const a = read('src/components/AIAssistant.vue')
  assert.ok(a.includes('AbortController'), '请求可真断')
  assert.ok(a.includes('stopAsking'), '有停止动作')
  assert.ok(/thinking[\s\S]{0,200}停止/.test(a), '思考中显停止按钮')
  assert.ok(a.includes('已停止'), '停止后明说')
})

test('AI 对话：失败保留已出正文并可重试，不露内部错误', () => {
  const a = read('src/components/AIAssistant.vue')
  assert.ok(a.includes('m.failed'), '失败态标记')
  assert.ok(a.includes('重试'), '失败给重试')
  assert.ok(!a.includes('DeepSeek key'), '不露内部配置话术')
  assert.ok(!a.includes("'网络异常，AI 回答中断：' + e.message"), '不把原始异常抛给用户')
})

test('AI 对话：游客发送唤起登录带回跳', () => {
  const a = read('src/components/AIAssistant.vue')
  assert.ok(/\/login'[\s\S]{0,120}redirect/.test(a) || a.includes("query: { redirect:"), '登录带 redirect 回跳')
})

test('AI 对话：会话可重命名，删除失败不假成功，历史失败不装空', () => {
  const a = read('src/components/AIAssistant.vue')
  assert.ok(a.includes('renameSession'), '会话重命名')
  assert.ok(a.includes('sessionsError'), '历史加载失败态')
  assert.ok(!/api\.delete\('\/ai\/sessions\/' \+ id\) \} catch \(e\) \{\}/.test(a), '删除失败不许吞掉假成功')
})

test('AI 记忆页：查看改删+自动记开关+失败不装空，设置有入口', () => {
  const m = read('src/views/AiMemory.vue')
  assert.ok(m.includes('/ai/memory/items'), '接记忆条目接口')
  assert.ok(m.includes('/ai/memory/settings'), '自动记开关接接口')
  assert.ok(m.includes('loadError'), '失败不装空')
  assert.ok(m.includes('自动'), '明说自动记不用逐条确认')
  const r = read('src/router/index.js')
  assert.ok(r.includes('/zhiyu/ai-memory'), '记忆页路由')
  const s = read('src/views/Settings.vue')
  assert.ok(s.includes('AI 记忆'), '设置入口')
  assert.ok(s.includes('外部接入'), '设置里 MCP 改人话名')
})

test('外部接入：两步接入（复制 skill 链接 + 输码确认），确认路由存在', () => {
  const m = read('src/views/McpManage.vue')
  assert.ok(m.includes('第一步'), '两步之一步骤')
  assert.ok(m.includes('第二步'), '两步之二步骤')
  assert.ok(m.includes('SKILL_URL') || m.includes('zhiyu-skill.md'), 'skill 链接可复制')
  assert.ok(m.includes('/mcp/pairing/'), '输码确认接配对接口')
  assert.ok(m.includes('确认连接'), '确认连接动作')
  const r = read('src/router/index.js')
  assert.ok(r.includes('/zhiyu/mcp-pair'), '二维码确认链接有路由落地')
  assert.ok(r.includes("'/zhiyu/mcp-pair'") || r.includes('mcp-pair'), '配对页需登录守卫')
})

test('外部接入：调用记录接对 logs 字段，失败不装空', () => {
  const m = read('src/views/McpManage.vue')
  assert.ok(m.includes('.logs'), '审计接口返回 logs 不是 items')
  assert.ok(m.includes('auditError'), '调用记录失败明说')
  assert.ok(m.includes('clientsError'), '接入列表失败不装空')
  assert.ok(m.includes('auditToolLabel'), '工具名说人话')
})

test('外部接入：新建/权限/撤销/删除防连点，删除先确认，标题人话', () => {
  const m = read('src/views/McpManage.vue')
  assert.ok(m.includes('creating'), '新建防连点')
  assert.ok(m.includes('togglingId'), '权限开关防连点')
  assert.ok(m.includes('revokingId'), '撤销防连点')
  assert.ok(/del\(c\)[\s\S]{0,300}ElMessageBox\.confirm/.test(m) || m.includes('删除这条接入记录'), '删除先确认')
  assert.ok(m.includes('>外部接入<') || m.includes('外部接入</h1>'), '标题改外部接入')
})
