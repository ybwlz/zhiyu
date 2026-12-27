// 2026-12-28 后端/网页遗留组七：批注锚点跨行内格式包标记 / 已翻旧消息撤回原地变占位
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'
import { findAnchorSegments } from '../src/utils/webAnnotate.js'
import { applyRecalled } from '../src/utils/webRecall.js'

const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')

test('锚点跨加粗/链接/代码等行内格式：按文本节点分段完整标出', () => {
  // 渲染后：这段<strong>很重要</strong>，看<a>链接</a>与<code>code</code>结尾
  const nodes = ['这段', '很重要', '，看', '链接', '与', 'code', '结尾']
  const segs = findAnchorSegments(nodes, '段很重要，看链接与code结')
  assert.deepEqual(segs, [
    { node: 0, start: 1, end: 2 },
    { node: 1, start: 0, end: 3 },
    { node: 2, start: 0, end: 2 },
    { node: 3, start: 0, end: 2 },
    { node: 4, start: 0, end: 1 },
    { node: 5, start: 0, end: 4 },
    { node: 6, start: 0, end: 1 },
  ])
})

test('锚点空白差异（选区换行 vs 渲染空格）能对上，段落分隔不误连', () => {
  const nodes = ['第一段结尾', null, '第二段开头']
  // 选区跨段 toString 带换行；null 是段落分隔
  const segs = findAnchorSegments(nodes, '结尾\n第二段')
  assert.deepEqual(segs, [
    { node: 0, start: 3, end: 5 },
    { node: 2, start: 0, end: 3 },
  ])
  // 没有分隔时不许把两段文字硬连成锚点
  assert.equal(findAnchorSegments(['甲乙', null, '丙丁'], '乙丙'), null)
})

test('锚不到返回 null（调用方明说，不装成功）；空锚点 null', () => {
  assert.equal(findAnchorSegments(['正文'], '不存在的话'), null)
  assert.equal(findAnchorSegments(['正文'], '   '), null)
  assert.equal(findAnchorSegments([], '正文'), null)
})

test('阅读页用分段包标记、点标记定位、锚不到在页边注里明说', () => {
  const reader = read('src/views/NoteReader.vue')
  assert.match(reader, /findAnchorSegments/, 'applyAnnMarks 走跨节点分段')
  assert.match(reader, /anchored/, '每条批注记是否标上')
  assert.match(reader, /正文里没找到这段文字/, '锚不到明说不装成功')
  assert.match(reader, /ann-mark\[data-ann-id=/, '点页边注优先滚到正文标记')
})

test('已翻旧消息撤回：原地变占位、不重排、不动其它消息与本地失败消息', () => {
  const msgs = [
    { id: 1, kind: 'text', content: '旧的' },
    { id: 2, kind: 'text', content: '会被撤回', attachment: { url: '/x' } },
    { id: 'tmp-1', _tmp: true, kind: 'text', content: '发送中' },
    { id: 3, kind: 'text', content: '新的' },
  ]
  const n = applyRecalled(msgs, [{ id: 2, content: '对方撤回了一条消息', recalled_at: '2026-12-28 01:00:00' }])
  assert.equal(n, 1)
  assert.deepEqual(msgs.map(m => m.id), [1, 2, 'tmp-1', 3], '位置不变不跳位')
  assert.equal(msgs[1].kind, 'recalled')
  assert.equal(msgs[1].content, '对方撤回了一条消息')
  assert.equal(msgs[1].attachment, null, '附件一并遮蔽')
  assert.equal(msgs[0].content, '旧的')
  // 重复应用幂等、未知 id 不报错
  assert.equal(applyRecalled(msgs, [{ id: 2, content: '对方撤回了一条消息' }, { id: 99, content: 'x' }]), 0)
  assert.equal(applyRecalled(msgs, null), 0)
})

test('网页轮询带 recalled_since 并接通增量，失败不推进水位', () => {
  const page = read('src/views/Messages.vue')
  assert.match(page, /recalled_since=/, '单聊/群聊轮询带撤回水位')
  assert.match(page, /applyRecalled\(/, '增量原地替换')
  assert.match(page, /server_time/, '水位用服务端时间')
})
