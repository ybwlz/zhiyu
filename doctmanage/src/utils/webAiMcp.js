// 网页 AI 助手与外部接入走查（2026-12-27）纯函数：配对码、
// 存为笔记不再按意图分类（2026-12-29 真 agent：入口常驻、用户自己点）、
// 调用记录工具名、依据行。与 App 既定形态对齐，可单测。

export const SKILL_URL = 'https://www.zhiyur.cn/skill/zhiyu-skill.md'
export const SKILL_ZIP_URL = 'https://www.zhiyur.cn/skill/zhiyu-skill.zip'

// 配对码容错：去空格/横线、转大写，拼回 XXXX-XXXX；不对返回 ''
export function normalizePairCode(code) {
  const raw = String(code || '').toUpperCase().replace(/[^A-Z0-9]/g, '')
  if (raw.length !== 8) return ''
  return raw.slice(0, 4) + '-' + raw.slice(4)
}

// 调用记录工具名说人话，未知工具不露内部码
const TOOL_LABELS = {
  search_notes: '搜索笔记', read_note: '读取笔记', list_notes: '列出笔记',
  create_note: '新建笔记', update_note: '修改笔记', delete_note: '删除笔记',
  list_folders: '查看文件夹', create_folder: '新建文件夹',
  list_collections: '查看合集', get_collection: '读取合集',
  create_collection: '新建合集', add_to_collection: '加入合集',
  search_series: '搜索系列', list_tags: '查看标签', add_tag: '加标签',
  create_flashcard: '建闪卡', list_flashcards: '查看闪卡',
  generate_questions: '出题', list_questions: '查看题库',
  export_note: '导出笔记', upload_cover: '上传封面',
  pairing_approved: '确认连接', pairing_denied: '拒绝连接',
  pairing_claimed: '连接完成', confirmation_approve: '批准删除',
  confirmation_reject: '拒绝删除',
}
export function auditToolLabel(name) {
  return TOOL_LABELS[name] || '调用工具'
}

// 依据行：只挂真用到的笔记，紧凑一行（标题去重、最多 3 篇）
export function citationLine(notes) {
  const seen = new Set()
  const out = []
  for (const n of notes || []) {
    const title = String(n?.title || '').trim()
    if (!title || seen.has(title)) continue
    seen.add(title)
    // 后端真引用 citations 用 doc_key；旧形态 id/public_id 兼容
    const key = n.doc_key || n.public_id || n.id
    out.push({ id: key, public_id: key, title })
    if (out.length >= 3) break
  }
  return out
}

// 配对状态人话
export function pairingStatusLabel(s) {
  return { pending: '等你确认', approved: '已连接', denied: '已拒绝', expired: '已过期' }[s] || '状态未知'
}
