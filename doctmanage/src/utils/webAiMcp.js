// 网页 AI 助手与外部接入走查（2026-12-27）纯函数：配对码、存为笔记意图、
// 调用记录工具名、依据行。与 App 既定形态对齐，可单测。

export const SKILL_URL = 'https://www.zhiyur.cn/skill/zhiyu-skill.md'
export const SKILL_ZIP_URL = 'https://www.zhiyur.cn/skill/zhiyu-skill.zip'

// 配对码容错：去空格/横线、转大写，拼回 XXXX-XXXX；不对返回 ''
export function normalizePairCode(code) {
  const raw = String(code || '').toUpperCase().replace(/[^A-Z0-9]/g, '')
  if (raw.length !== 8) return ''
  return raw.slice(0, 4) + '-' + raw.slice(4)
}

// 存为笔记只在明确要存/写成文时出现：问能力（你会做什么/能对笔记做什么）
// 和诊断检查不误弹；正文太短（操作反馈/闲聊）不弹。
export function shouldOfferSaveNote(intent, aiContent) {
  const q = String(intent || '')
  const body = String(aiContent || '').trim()
  if (body.length <= 100) return false
  if (/你会做什么|你能做什么|能对.*做什么|有什么功能|介绍一下你自己|你是谁/.test(q)) return false
  if (/看看|检查|审查|审阅|体检|有什么问题|有没有问题|有问题吗|毛病|评价一下|咋样|怎么样|挑错|找茬|质量/.test(q)) return false
  // AI 在反问征询，不把对话存成笔记
  if (/(?:你看|你(?:觉得|想|说)|请问|要不要|是否要|回复「|请(?:告诉|回复|选择)|你可以选择|需要我).{0,30}(?:吗|吧|呢|？|\?|即可|告诉|回复)/.test(body)) return false
  if (/存为笔记|保存为笔记|整理成笔记|写成笔记|写一[篇个]|写篇|生成一[篇份个]|起草|续写|帮我写|写一份|写个提纲|做一份|整理成|总结成|编成/.test(q)) return true
  if (/总结|整理|提纲|大纲/.test(q) && !/你会|你能|功能/.test(q)) return true
  // 明确问了知识性内容且回答有实质长度 → 也给存为笔记（闲聊/问候不给）
  if (/^(你好|您好|哈喽|hello|hi|嗨|谢谢|感谢|再见|拜拜|晚安|在吗)[呀啊呢哦嘛哈\s!！。,.，~～]*$/i.test(q.trim())) return false
  return body.length >= 200 && /什么是|为什么|怎么|如何|区别|原理|定义|解释|讲讲|介绍一下|有哪些|是什么|含义|作用|方法|步骤|公式|定理|概念/.test(q)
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
