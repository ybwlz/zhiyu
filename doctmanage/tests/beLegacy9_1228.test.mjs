// 后端/网页遗留组九（2026-12-28）：@ 面板键盘选 + 网页评论 @ 选人。
// 核真（改前）：群聊 @ 面板只有鼠标点选，上下键/回车选不了（回车直接
// 把没选完的消息发出去）、Esc 关不掉、无选中高亮；网页评论输入没有
// @ 选人（只有一行手打提示），作者没评论时更 @ 不到。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import {
  mentionQueryAtEnd, filterMentionCandidates, moveMentionIndex, applyMentionPick,
} from '../src/utils/mentionPicker.js'

const msg = readFileSync(new URL('../src/views/Messages.vue', import.meta.url), 'utf8')
const reader = readFileSync(new URL('../src/views/NoteReader.vue', import.meta.url), 'utf8')

const people = [
  { id: 1, username: 'alice', nickname: '小明' },
  { id: 2, username: 'bob', nickname: '小红' },
  { id: 3, username: 'carol', nickname: '阿明' },
]

test('@ 触发串：只认末尾 @ 后未打完的词，邮箱不触发', () => {
  assert.equal(mentionQueryAtEnd('你好 @'), '')
  assert.equal(mentionQueryAtEnd('你好 @小'), '小')
  assert.equal(mentionQueryAtEnd('@alice 你好'), null)
  assert.equal(mentionQueryAtEnd('发到 a@b.com'), null)
  assert.equal(mentionQueryAtEnd('没有艾特'), null)
  assert.equal(mentionQueryAtEnd(''), null)
})

test('候选过滤：排除自己，按昵称/用户名过滤', () => {
  assert.deepEqual(filterMentionCandidates(people, '', 1).map(p => p.id), [2, 3])
  assert.deepEqual(filterMentionCandidates(people, '明', 9).map(p => p.id), [1, 3])
  assert.deepEqual(filterMentionCandidates(people, 'BOB', 9).map(p => p.id), [2])
  assert.deepEqual(filterMentionCandidates(people, '不存在', 9), [])
})

test('上下键移动选中：两端绕回，空候选不选', () => {
  assert.equal(moveMentionIndex(0, 1, 3), 1)
  assert.equal(moveMentionIndex(2, 1, 3), 0)
  assert.equal(moveMentionIndex(0, -1, 3), 2)
  assert.equal(moveMentionIndex(0, 1, 0), -1)
})

test('选中插入 @用户名 + 空格（后端精确命中口径）', () => {
  assert.equal(applyMentionPick('你好 @小', 'alice'), '你好 @alice ')
  assert.equal(applyMentionPick('@', 'bob'), '@bob ')
})

test('群聊 @ 面板键盘：上下选/回车 Tab 确认/Esc 关闭/选中高亮，鼠标不回归', () => {
  assert.match(msg, /mentionIndex/)
  assert.match(msg, /ArrowDown/)
  assert.match(msg, /ArrowUp/)
  assert.match(msg, /Escape/)
  assert.match(msg, /'Tab'/)
  assert.match(msg, /mention-row.*active|active.*mention-row|mention-active/)
  assert.match(msg, /aria-selected/)
  assert.match(msg, /@click="pickMention\(m\)"/) // 鼠标点选保留
  assert.match(msg, /@mouseenter/) // 鼠标悬停同步选中项
})

test('网页评论 @ 选人：接候选接口（含作者）、键盘可选、插入 @用户名', () => {
  assert.match(reader, /mention-candidates/)
  assert.match(reader, /is_author/)
  assert.match(reader, /ArrowDown/)
  assert.match(reader, /Escape/)
  assert.match(reader, /applyMentionPick/)
})

test('免打扰文案与 @ 仍提醒口径一致', () => {
  assert.match(msg, /@你仍会提醒|@ 你仍会提醒/)
})
