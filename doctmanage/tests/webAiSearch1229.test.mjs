// 2026-12-29 网页 AI 聊天/搜索/通知复走契约：
// ① 问「你会做什么」不弹存为笔记（常驻按钮回潮）；存为笔记只在模型
//    出草稿卡时出现，普通回答不挂。工具细节不展示、依据只挂真引用、
//    思考默认折叠不回潮。
// ② 搜索结果要有用户与标签两区（此前只有合集+笔记，「搜人」按钮
//    点进去根本搜不到人）：用户区走 /users/search 分页、失败明说
//    留旧；标签区走 /search/tags 分页、点标签按标签搜笔记。
//    空态要等四区都空才下结论。
// ③ AI 整页宽屏限宽居中、长文预览标题与正文同宽对齐。
// ④ 通知查看更多切分类后旧请求不许把别类通知追加进来。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')

test('AI：普通回答不常驻存为笔记，只认模型草稿卡', () => {
  const a = read('src/components/AIAssistant.vue')
  assert.ok(!a.includes('存为笔记入口常驻'), '不许每条回答都挂存为笔记')
  assert.ok(a.includes('if (assistantMsg.draft && !aiChanged)'),
    'save-note 只在模型出草稿卡时加，普通回答不挂')
  assert.ok(a.includes('obj.note_draft'), '草稿卡只由模型工具产生')
  assert.ok(!a.includes('aiIsQuestion'), '死代码意图正则清掉，不留半套分类')
})

test('AI：工具细节不展示、依据只挂真引用、思考默认折叠', () => {
  const a = read('src/components/AIAssistant.vue')
  assert.ok(!/ai-tool|tool_call.*label|调用：/.test(a), '不展示工具调用细节')
  assert.ok(a.includes('obj.citations'), '依据只认后端真引用')
  assert.ok(!/cites\s*=\s*citationLine\(ctxNotes\)/.test(a))
  assert.ok(a.includes('reasoningOpen: false'), '思考默认折叠')
  assert.ok(a.includes('查看思考过程'), '思考折叠入口在')
})

test('AI 整页宽屏限宽：消息/推荐/输入栏同宽居中，长文标题与正文对齐', () => {
  const a = read('src/components/AIAssistant.vue')
  assert.match(a, /\.ai-assistant\.is-page \.ai-messages/, '整页消息区限宽规则')
  assert.ok(a.includes('860px'), '聊天列限宽 860')
  assert.match(a, /\.ai-doc-head[^}]*760px|\.ai-doc-head[^}]*calc\(\(100% - 760px\)/,
    '长文预览头与 760 正文同宽对齐')
})

test('搜索：用户区与标签区分页、失败留旧、空态等四区', () => {
  const s = read('src/views/NotesSquare.vue')
  assert.ok(s.includes("'/users/search'"), '用户区走后端用户搜索')
  assert.ok(s.includes("'/search/tags'"), '标签区走后端标签搜索')
  assert.ok(s.includes('searchUsers'), '有用户结果状态')
  assert.ok(s.includes('searchTags'), '有标签结果状态')
  assert.ok(s.includes('loadMoreSearchUsers'), '用户可翻页')
  assert.ok(s.includes('loadMoreSearchTags'), '标签可翻页')
  assert.ok(s.includes('用户这部分没搜成'), '用户失败明说不装没有')
  assert.ok(s.includes('标签这部分没搜成'), '标签失败明说不装没有')
  assert.match(s, /feedItems\.length === 0 && !searchSeries\.length[^"]*searchUsers/,
    '空态须等用户区也空')
  assert.ok(s.includes('相关的合集、用户、标签或公开笔记'), '空态文案覆盖四区')
  assert.ok(s.includes('搜索笔记、合集、用户或标签'), '搜索框提示明说能搜人')
})

test('通知：查看更多有分类守卫，旧请求不串类', () => {
  const n = read('src/views/Notifications.vue')
  const more = n.slice(n.indexOf('async function loadMore'), n.indexOf('function pickCat'))
  assert.ok(more.includes('loadSeq') && more.includes('cat.value'),
    'loadMore 须带序号+分类守卫')
})
