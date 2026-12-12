import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  isPaperDoc, canPaperNote, canPipeline, pipelineFailureMessage,
  parseAiTask, parsePaperNoteResult, parsePipelineResult,
  questionConfirmPayload, flashcardConfirmPayload,
  upsertAiTaskEntry, aiTaskTitle,
} from '../src/utils/webPipeline.js'

const me = { id: 7 }
const paper = { id: 11, user_id: 7, visibility: 'private', attachment: 'imports/a.pdf', title: '讲义' }
const ownNote = { id: 12, user_id: 7, visibility: 'private', attachment: '', title: '我的笔记' }
const publicNote = { id: 13, user_id: 9, visibility: 'public', attachment: '', title: '别人的公开笔记' }
const privateOther = { id: 14, user_id: 9, visibility: 'private', attachment: 'imports/b.pdf', title: '别人的私密纸' }

test('纸判定与后端同口径：pdf/office 原文件才算纸', () => {
  assert.equal(isPaperDoc(paper), true)
  assert.equal(isPaperDoc({ attachment: 'imports/x.DOCX' }), true)
  assert.equal(isPaperDoc({ attachment: 'imports/x.md' }), false)
  assert.equal(isPaperDoc(ownNote), false)
  assert.equal(isPaperDoc(null), false)
})

test('AI整理只给纸的作者本人，游客和别人都不给', () => {
  assert.equal(canPaperNote(paper, me), true)
  assert.equal(canPaperNote(privateOther, me), false)
  assert.equal(canPaperNote(paper, null), false)
  assert.equal(canPaperNote(ownNote, me), false)
})

test('出题/闪卡入口：自己私密和别人公开给，别人私密不给，游客不直接建', () => {
  assert.equal(canPipeline(ownNote, me), true)
  assert.equal(canPipeline(publicNote, me), true)
  assert.equal(canPipeline(privateOther, me), false)
  assert.equal(canPipeline(publicNote, null), false)
})

test('失败机器码翻成人话，段失败明说哪段，中文原文不改写', () => {
  assert.match(pipelineFailureMessage('segment_failed:2/5'), /第 2 段（共 5 段）/)
  assert.match(pipelineFailureMessage('too_many_pages'), /300 页/)
  assert.match(pipelineFailureMessage('no_text_found'), /没识别出文字/)
  assert.match(pipelineFailureMessage('empty_pipeline_result'), /没生成出能用的内容/)
  assert.equal(pipelineFailureMessage('AI 服务未配置'), 'AI 服务未配置')
  assert.match(pipelineFailureMessage(''), /请重试/)
})

test('任务信封解析：形状不对返回 null', () => {
  const t = parseAiTask({ ok: true, data: { task_id: 't_3', kind: 'pipeline', status: 'done', result: { a: 1 }, error: null } })
  assert.equal(t.taskId, 't_3')
  assert.equal(t.status, 'done')
  assert.equal(parseAiTask({ ok: false, error: {} }), null)
  assert.equal(parseAiTask(null), null)
  assert.equal(parseAiTask({ ok: true, data: {} }), null)
})

test('整理结果与流水线结果解析带来源回溯', () => {
  const p = parsePaperNoteResult({ draft_id: 5, draft_title: '讲义（整理）', source_doc_id: 11 })
  assert.deepEqual(p, { draftId: 5, draftTitle: '讲义（整理）', sourceDocId: 11 })
  assert.equal(parsePaperNoteResult({ draft_id: 'x' }), null)
  const r = parsePipelineResult({ target: 'questions', source: { type: 'draft', id: 5, title: '讲义' }, items: [{ stem: 'q' }] })
  assert.equal(r.target, 'questions')
  assert.equal(r.sourceType, 'draft')
  assert.equal(r.items.length, 1)
  assert.equal(parsePipelineResult({ target: 'nope', source: { id: 1 }, items: [] }), null)
})

test('确认入库载荷：题目透传依据/知识点，草稿来源不冒充笔记', () => {
  const q = questionConfirmPayload({
    stem: '题干', qtype: 'single', options: [{ key: 'A', text: '甲' }], answer: ['A'],
    explanation: '解析', source_quote: '原文句', knowledge_tag: '函数', difficulty: 2,
    source_type: null, source_id: null,
  })
  assert.equal(q.stem, '题干')
  assert.equal(q.source_quote, '原文句')
  assert.equal(q.knowledge_tag, '函数')
  assert.equal(q.source_type, undefined)
  assert.equal(q.source_id, undefined)
  const c = flashcardConfirmPayload({ front: '正面', back: '背面', source_quote: '原文句', source_note_id: 12 })
  assert.deepEqual(c, { front: '正面', back: '背面', source: 'ai', source_quote: '原文句', source_note_id: 12 })
  const c2 = flashcardConfirmPayload({ front: 'f', back: 'b', source_note_id: null })
  assert.equal(c2.source_note_id, undefined)
})

test('本地任务登记：同任务更新不重复，新任务排前面，最多留 30 条', () => {
  let list = upsertAiTaskEntry([], { taskId: 't_1', kind: 'paper_note', title: '整理讲义', status: 'pending' })
  list = upsertAiTaskEntry(list, { taskId: 't_2', kind: 'pipeline', title: '出题', status: 'pending' })
  list = upsertAiTaskEntry(list, { taskId: 't_1', status: 'done' })
  assert.equal(list.length, 2)
  assert.equal(list[0].taskId, 't_2')
  assert.equal(list[1].status, 'done')
  assert.equal(list[1].title, '整理讲义')
})

test('任务标题人话', () => {
  assert.equal(aiTaskTitle('paper_note', null, '讲义'), 'AI 整理《讲义》成笔记')
  assert.equal(aiTaskTitle('pipeline', 'questions', '讲义'), '从《讲义》出题')
  assert.equal(aiTaskTitle('pipeline', 'flashcards', ''), '生成闪卡')
})
