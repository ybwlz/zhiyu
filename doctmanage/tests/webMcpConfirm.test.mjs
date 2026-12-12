import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  confirmActionLabel, confirmWho, confirmWhat, confirmWhen,
  pendingCountOf, normalizeConfirmations, removeDecided,
  decideErrorMsg, decideSuccessMsg,
} from '../src/utils/webMcpConfirm.js'

const row = {
  id: 7, action: 'delete_note', client_name: '我的电脑',
  summary: '删除笔记《高数笔记》（进回收站，30 天内可恢复）',
  status: 'pending', created_at: '2026-12-12 22:00:00',
  expires_at: '2026-12-19 22:00:00',
}

test('每条明说谁要删什么', () => {
  assert.equal(confirmActionLabel('delete_note'), '删笔记')
  assert.equal(confirmActionLabel('delete_flashcard'), '删闪卡')
  assert.equal(confirmActionLabel('delete_question'), '删题目')
  assert.equal(confirmWho(row), '我的电脑')
  assert.equal(confirmWho({ client_name: '' }), '未命名接入')
  assert.match(confirmWhat(row), /高数笔记/)
  assert.match(confirmWhat({ action: 'delete_flashcard', summary: '' }), /闪卡/)
})

test('明说何时过期、没批就不删', () => {
  assert.match(confirmWhen(row), /2026-12-19 22:00/)
  assert.match(confirmWhen(row), /过期/)
  assert.match(confirmWhen(row), /不删|不会删/)
  assert.match(confirmWhen({ ...row, expires_at: null }), /不会自动过期/)
})

test('待确认条数与列表归一', () => {
  assert.equal(pendingCountOf({ pending_count: 3, confirmations: [row] }), 3)
  assert.equal(pendingCountOf({ confirmations: [row] }), 1)
  assert.equal(pendingCountOf(null), 0)
  assert.deepEqual(normalizeConfirmations({ confirmations: [row, { status: 'pending' }, null] }).map((x) => x.id), [7])
  assert.deepEqual(normalizeConfirmations(null), [])
  assert.deepEqual(removeDecided([row, { id: 8 }], 7).map((x) => x.id), [8])
})

test('批准/拒绝成功人话', () => {
  assert.match(decideSuccessMsg(true, { executed: true, result: '已进回收站' }), /已批准/)
  assert.match(decideSuccessMsg(true, { executed: true, result: '已进回收站' }), /已进回收站/)
  assert.match(decideSuccessMsg(true, { already: true }), /已经批准过/)
  assert.match(decideSuccessMsg(false, { executed: false }), /已拒绝/)
  assert.match(decideSuccessMsg(false, { executed: false }), /不会删/)
  assert.match(decideSuccessMsg(false, { already: true }), /已经拒绝过/)
})

test('过期410/已处理409/不存在404 失败明说没执行', () => {
  assert.match(decideErrorMsg(410, '这条请求已过期，没有执行', true), /已过期/)
  assert.match(decideErrorMsg(410, '', true), /没有删|没删/)
  assert.match(decideErrorMsg(409, '这条请求已经处理过了，没有执行', true), /已经处理过/)
  assert.match(decideErrorMsg(404, '待确认请求不存在', false), /不存在/)
  assert.match(decideErrorMsg(500, '', true), /批准失败/)
  assert.match(decideErrorMsg(0, '', false), /拒绝失败/)
})
