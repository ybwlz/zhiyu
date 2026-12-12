import { test } from 'node:test'
import assert from 'node:assert/strict'
import { saveMode, saveButtonLabel, isUploadUrl, needsResign } from '../src/utils/webSync.js'

test('新建笔记进草稿箱，不直接建正式笔记', () => {
  assert.equal(saveMode({ isEdit: false, liveVisibility: null }), 'draft-box')
})
test('改已发布（公开）笔记进修改稿，线上版不动', () => {
  assert.equal(saveMode({ isEdit: true, liveVisibility: 'public' }), 'edit-draft')
})
test('改未发布（私密）笔记直接自动保存', () => {
  assert.equal(saveMode({ isEdit: true, liveVisibility: 'private' }), 'direct')
})
test('按钮文案与口径一致', () => {
  assert.equal(saveButtonLabel('draft-box'), '完成')
  assert.equal(saveButtonLabel('edit-draft'), '更新发布')
  assert.equal(saveButtonLabel('direct'), '保存')
})
test('私有上传图过期才重签，公开/外链不碰', () => {
  assert.equal(isUploadUrl('/uploads/chat/a.png?exp=1&sig=x'), true)
  assert.equal(isUploadUrl('https://www.zhiyur.cn/uploads/a.png'), true)
  assert.equal(isUploadUrl('https://example.com/a.png'), false)
  assert.equal(needsResign('/uploads/a.png', false), true)
  assert.equal(needsResign('/uploads/a.png', true), false)
  assert.equal(needsResign('data:image/png;base64,x', false), false)
})
