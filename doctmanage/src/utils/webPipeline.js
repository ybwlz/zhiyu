// 网站版 AI 流水线入口纯函数（可单测）：纸 AI 整理成笔记、笔记/草稿
// 出题与生成闪卡，走后端既有 ai/tasks（kind=paper_note / pipeline，
// 已部署，网站版零后端改动）。明确点才建任务；产物待确认，不自动
// 进题库/牌组，确认走既有逐条 POST /questions、/flashcards。
// 后端没有任务列表接口，网站版把自己建的任务登记在本机浏览器
// （zy_web_ai_tasks），任务中心按编号轮询，与 App 任务中心同口径。

import { t } from '../i18n/index.js'
export const AI_TASK_REGISTRY_KEY = 'zy_web_ai_tasks'

// 与后端 preview_routes.DIRECT_EXT / CONVERTIBLE_EXT 同口径
export const PAPER_EXTS = ['pdf', 'docx', 'pptx', 'xlsx', 'doc', 'ppt', 'xls']

export function attachmentExt(doc) {
  const att = String(doc?.attachment || '')
  const dot = att.lastIndexOf('.')
  return dot >= 0 ? att.slice(dot + 1).toLowerCase() : ''
}

export const isPaperDoc = (doc) => PAPER_EXTS.includes(attachmentExt(doc))

const isOwn = (doc, user) => !!doc && !!user && doc.user_id === user.id

// 纸 AI 整理：只认纸的作者本人（后端别人的纸按不存在 404）
export const canPaperNote = (doc, user) => isOwn(doc, user) && isPaperDoc(doc)

// 出题/闪卡：自己的笔记（私密也行）或公开笔记；别人私密不给入口
// （后端 403），游客先登录再建。
export const canPipeline = (doc, user) =>
  !!doc && !!user && (isOwn(doc, user) || doc.visibility === 'public')

// 列表操作单入口（书房/我的列表，与 App note-list-pipeline 同口径）：
// ownList 表示这份列表本身就是自己的（书房 scope=mine、我的私密 tab），
// 接口不一定带 user_id，自己私密也给；其余按 canPipeline 判，
// 游客在公开笔记上也看得到入口，点下去先登录、不直接建任务。
export const showListPipeline = (doc, user, ownList = false) =>
  !!doc && (ownList === true || canPipeline(doc, user) || (!user && doc.visibility === 'public'))

// 列表点「出题到任务中心/生成闪卡」才建的载荷；目标或编号不对返回 null 不建
export function listPipelinePayload(doc, target) {
  if (!doc || doc.id == null || !['questions', 'flashcards'].includes(target)) return null
  return { kind: 'pipeline', target, resource_id: doc.id }
}

export function aiTaskTitle(kind, target, title) {
  const name = String(title || '').trim()
  if (kind === 'paper_note') return name ? t('AI 整理《{p1}》成笔记', { p1: name }) : t('AI 整理成笔记')
  if (target === 'flashcards') return name ? t('从《{p1}》生成闪卡', { p1: name }) : t('生成闪卡')
  return name ? t('从《{p1}》出题', { p1: name }) : t('出题')
}

// ai/tasks 失败文案：机器码翻成人话（与 App zyAiTaskFailureMessage
// 同口径）；已经是中文的后端原文原样显示。
export function pipelineFailureMessage(error) {
  const e = String(error || '').trim()
  if (!e) return t('生成失败，请重试')
  const seg = e.match(/^segment_failed:(\d+)\/(\d+)$/)
  if (seg) return t('整理到第 {p1} 段（共 {p2} 段）时失败了，整份没整理完、原纸没动，点重试再试一次', { p1: seg[1], p2: seg[2] })
  const map = {
    empty_content: t('这篇笔记还没有内容，没法生成'),
    unsupported_kind: t('这种任务暂时还不支持'),
    resource_not_found: t('笔记不存在或已被删除'),
    bad_input_ref: t('任务参数不对，生成失败'),
    no_text_found: t('这份纸没识别出文字，没法整理；换清楚一点的扫描再试'),
    too_many_pages: t('页数超过 300 页，实在太长了；拆成几份再试'),
    too_much_text: t('内容太长，一次整理不完；拆成几份再试'),
    not_paper: t('这不是一份纸，没法这样整理'),
    no_source_file: t('原文件找不到了，没法整理'),
    ocr_unavailable: t('服务器文字识别暂时不可用，稍后再试'),
    ocr_failed: t('文字识别失败，点重试再试一次'),
    convert_failed: t('原文件读不出来，点重试再试一次'),
    read_failed: t('原文件读不出来，点重试再试一次'),
    empty_result: t('AI 这次没整理出内容，点重试再试一次'),
    empty_pipeline_content: t('这篇还没有内容，没法出题或抽卡'),
    empty_pipeline_result: t('AI 这次没生成出能用的内容，点重试再试一次'),
  }
  return map[e] || e
}

// GET /api/ai/tasks/<id> 新信封 → 任务对象；形状不对返回 null
export function parseAiTask(body) {
  if (!body || body.ok !== true || !body.data) return null
  const d = body.data
  if (!d.task_id) return null
  return {
    taskId: String(d.task_id),
    kind: d.kind || '',
    status: d.status || '',
    result: d.result && typeof d.result === 'object' ? d.result : null,
    error: d.error || null,
    stale: d.stale === true,
  }
}

export function parsePaperNoteResult(result) {
  if (!result || typeof result.draft_id !== 'number' || typeof result.source_doc_id !== 'number') return null
  return {
    draftId: result.draft_id,
    draftTitle: result.draft_title || '',
    sourceDocId: result.source_doc_id,
  }
}

export function parsePipelineResult(result) {
  if (!result || !['questions', 'flashcards'].includes(result.target)) return null
  const source = result.source
  if (!source || typeof source.id !== 'number' || !Array.isArray(result.items)) return null
  return {
    target: result.target,
    sourceType: source.type || '',
    sourceId: source.id,
    sourceTitle: source.title || '',
    items: result.items.filter((i) => i && typeof i === 'object'),
  }
}

// 待确认题目 → POST /api/questions 载荷（草稿来源 source 为空时不带，
// 不冒充某篇正式笔记；原文依据/知识点随题落库）
export function questionConfirmPayload(item) {
  const p = {
    stem: item.stem,
    qtype: item.qtype,
    options: item.options ?? null,
    answer: item.answer ?? null,
    explanation: item.explanation ?? null,
    source_quote: item.source_quote ?? null,
    knowledge_tag: item.knowledge_tag ?? null,
    difficulty: item.difficulty ?? 3,
  }
  if (item.source_type) p.source_type = item.source_type
  if (item.source_id != null) p.source_id = item.source_id
  return p
}

// 待确认闪卡 → POST /api/flashcards 载荷
export function flashcardConfirmPayload(item) {
  const p = { front: item.front, back: item.back, source: 'ai' }
  if (item.source_quote) p.source_quote = item.source_quote
  if (item.source_note_id != null) p.source_note_id = item.source_note_id
  return p
}

// 本地任务登记：新任务排前面，同编号更新合并（不丢标题/参数），留 30 条
export function upsertAiTaskEntry(list, entry) {
  const arr = Array.isArray(list) ? [...list] : []
  const i = arr.findIndex((t) => t.taskId === entry.taskId)
  if (i >= 0) arr[i] = { ...arr[i], ...entry }
  else arr.unshift(entry)
  return arr.slice(0, 30)
}

export function loadAiTaskRegistry(storage = globalThis.localStorage) {
  try {
    const v = JSON.parse(storage?.getItem(AI_TASK_REGISTRY_KEY) || '[]')
    return Array.isArray(v) ? v : []
  } catch { return [] }
}

export function saveAiTaskRegistry(list, storage = globalThis.localStorage) {
  try { storage?.setItem(AI_TASK_REGISTRY_KEY, JSON.stringify((list || []).slice(0, 30))) } catch { /* 忽略 */ }
}

export function registerAiTask(entry, storage = globalThis.localStorage) {
  const list = upsertAiTaskEntry(loadAiTaskRegistry(storage), entry)
  saveAiTaskRegistry(list, storage)
  return list
}
