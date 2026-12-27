// 2026-12-27 网页 AI 长文文件式预览 + AI 聊天二轮核真契约：
// 长文不刷屏给文件卡（标题/字数/摘录/状态）、点开整页看全文、
// 卡上存为笔记/复制；短回答照常气泡；问能力不误弹；依据只挂
// 后端真引用 citations 不挂检索捞到的 context_notes；停止真断
// 不把未显示缓冲整段倒出来；总结流式且错误说人话。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
const longBody = '# 光合作用\n\n' + '光反应在类囊体薄膜上进行，产生 ATP 和 NADPH。'.repeat(40)
  + '\n\n## 暗反应\n\n' + '卡尔文循环固定二氧化碳生成有机物。'.repeat(40)

test('纯函数：长文判定（800字或多级标题）、元问题/操作类不卡片化', async () => {
  const u = await import('../src/utils/webAiLongDoc.js')
  assert.equal(u.shouldFileCard('帮我写一篇光合作用的文章', longBody), true)
  assert.equal(u.shouldFileCard('什么是光合作用', '光合作用是植物利用光能合成有机物的过程。'.repeat(3)), false, '短回答照常气泡')
  assert.equal(u.shouldFileCard('你会做什么', longBody), false, '问能力长回答不误弹文件卡')
  assert.equal(u.shouldFileCard('你能对我的笔记做什么', longBody), false)
  assert.equal(u.shouldFileCard('把这篇笔记删掉', longBody), false, '操作类不卡片化')
  assert.equal(u.shouldFileCard('看看这篇有什么问题', longBody), false, '诊断检查不卡片化')
  const headed = '# 甲\n\n' + '内容一。'.repeat(40) + '\n\n## 乙\n\n' + '内容二。'.repeat(40)
  assert.equal(u.shouldFileCard('讲讲这个主题', headed), true, '多级标题且够长也成卡')
})

test('纯函数：文件卡元信息（标题/字数/摘录）与状态人话', async () => {
  const u = await import('../src/utils/webAiLongDoc.js')
  const meta = u.longDocMeta(longBody)
  assert.equal(meta.title, '光合作用')
  assert.ok(meta.chars >= 800, '字数按纯文本计')
  assert.ok(meta.excerpt.length > 10 && meta.excerpt.length <= 121)
  assert.ok(!meta.excerpt.includes('#'), '摘录不露 Markdown 标记')
  assert.equal(u.longDocMeta('没有标题的一段话。'.repeat(5)).title.length > 0, true)
  assert.match(u.longDocStatus({ stream: true, content: longBody }), /生成中.*字/)
  assert.match(u.longDocStatus({ stream: false, content: longBody }), /已完成.*字/)
  assert.match(u.longDocStatus({ stream: false, failed: true, content: longBody }), /没生成完|失败/)
  assert.match(u.longDocStatus({ stream: false, stopped: true, content: longBody }), /已停止/)
})

test('存为笔记：知识性长回答可存，问能力/闲聊不误弹', async () => {
  const u = await import('../src/utils/webAiMcp.js')
  assert.equal(u.shouldOfferSaveNote('什么是傅里叶变换，为什么有用', 'x'.repeat(300)), true)
  assert.equal(u.shouldOfferSaveNote('你会做什么', 'x'.repeat(300)), false)
  assert.equal(u.shouldOfferSaveNote('你好', 'x'.repeat(300)), false)
})

test('依据只挂真引用 citations，不挂检索捞到的 context_notes', async () => {
  const a = read('src/components/AIAssistant.vue')
  assert.ok(a.includes('obj.citations'), '读后端真引用字段')
  assert.ok(!/cites\s*=\s*citationLine\(ctxNotes\)/.test(a), '不把检索结果当依据')
  const u = await import('../src/utils/webAiMcp.js')
  assert.deepEqual(
    u.citationLine([{ doc_key: 'abc', title: '甲' }, { doc_key: 'def', title: '甲' }]),
    [{ id: 'abc', public_id: 'abc', title: '甲' }], 'citations 形态可点开且去重')
})

test('文件卡渲染：卡片替代气泡、整页预览、存为笔记/复制、失败重试', () => {
  const a = read('src/components/AIAssistant.vue')
  assert.ok(a.includes('ai-file-card'), '有文件卡')
  assert.ok(a.includes('ai-doc-page'), '点开整页预览不是大弹窗')
  assert.ok(a.includes('打开全文'), '卡上可打开')
  assert.ok(a.includes('longDocStatus'), '生成中/已完成/失败状态明说')
  assert.ok(/fileCard[\s\S]{0,80}shouldFileCard|shouldFileCard\([\s\S]{0,80}fileCard/.test(a), '流式中过门槛锁定卡片形态')
})

test('停止真断：abort 且不倒未显示缓冲，已出正文保留', () => {
  const a = read('src/components/AIAssistant.vue')
  assert.ok(a.includes('abortCtl.abort()'), '真断请求')
  const abortStart = a.indexOf("e.name === 'AbortError'")
  const abortBranch = a.slice(abortStart, a.indexOf('} else {', abortStart))
  assert.ok(!abortBranch.includes('flushType()'), '停止不把缓冲整段倒出来')
  assert.ok(a.includes('已停止'), '明说已停止')
})

test('AI 总结：流式逐段出、错误说人话不露原始异常', () => {
  const r = read('src/views/NoteReader.vue')
  assert.ok(r.includes('summary.value += obj.delta'), '总结流式追加')
  assert.ok(!r.includes("'网络异常：' + e.message"), '不露原始异常')
  assert.ok(!r.includes("summary.value += '\\n' + obj.error"), '不露后端原始错误帧')
})
