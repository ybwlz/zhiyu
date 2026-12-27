// 网页 AI 长文文件式预览（2026-12-27）：AI 写长新笔记/知识型长回答
// 给可点开的文件卡，不在对话框里流式刷屏（yao 2026-12-07 定案，
// App 已有同口径形态，网页补齐）。纯函数可单测。

// Markdown → 纯文本（字数/摘录用）：去标记、压空白
export function aiPlainText(content) {
  return String(content || '')
    .replace(/!\[[^\]]*\]\([^)]*\)/g, '')
    .replace(/\[([^\]]*)\]\([^)]*\)/g, '$1')
    .replace(/```[\s\S]*?```/g, ' ')
    .replace(/【知屿(?:应用|操作|标题)[:：][^】]*】/g, '')
    .replace(/[#>*`_~|]/g, '')
    .replace(/\s+/g, ' ')
    .trim()
}

// 问 AI 本身的元问题：回答再长也不出文件卡/存为笔记
export function isAiMetaQuestion(q) {
  const t = String(q || '').trim()
  return /(你|AI|助手|小屿|小卷|阿玄|团团).{0,6}(有什么用|有啥用|能干什么|能干啥|会干什么|会干啥|能做什么|能做啥|会做什么|会做啥|可以做什么|可以做啥|能做些什么|会做些什么|能帮我什么|能帮我做什么|会什么|会啥|做什么|做啥|干什么|干啥|是谁|叫什么|什么功能|有什么功能|有什么本事|有什么本领|有什么能力|有什么技能|用途|底层模型|什么模型|哪家模型)/i.test(t)
    || /介绍一下你自己|介绍下你自己|自我介绍|底层模型|什么模型|用的什么模型|哪家(的)?模型|模型是什么|what can you do|who are you/i.test(t)
}

// 操作类对话（删/改/查自己的东西、问 App 怎么用）：不卡片化
const OPERATIONAL_RE = /删掉|删除|改一下|修改|重命名|移动到|移到|列出我的|我的笔记有哪些|怎么用|如何使用|在哪里|在哪儿|打开设置|关注|取关|发私信|建文件夹|新建文件夹/
const DIAGNOSTIC_RE = /看看|检查|审查|审阅|体检|有什么问题|有没有问题|有问题吗|毛病|评价一下|咋样|怎么样|挑错|找茬|质量/
const SAVE_INTENT_RE = /存为笔记|保存为笔记|整理成笔记|写成笔记|写一[篇个]|写篇|生成一[篇份个]|起草|续写|帮我写|写一份|整理成|总结成|编成/

// 长文门：纯文本 ≥800 字，或多级标题（≥2 个标题）且 ≥300 字。
// 元问题/操作类/诊断检查永远不卡片化（明确说存笔记除外）；
// 短回答照常气泡。流式中途过门槛即锁定卡片形态（只增不减）。
export function shouldFileCard(question, answer) {
  const q = String(question || '')
  const plain = aiPlainText(answer)
  if (plain.length < 300) return false
  if (!SAVE_INTENT_RE.test(q) && (isAiMetaQuestion(q) || OPERATIONAL_RE.test(q) || DIAGNOSTIC_RE.test(q))) return false
  if (plain.length >= 800) return true
  const headings = (String(answer || '').match(/^#{1,6}\s+\S/gm) || []).length
  return headings >= 2
}

// 文件卡元信息：标题（首个 Markdown 标题 → 首句截断）、字数、开头摘录
export function longDocMeta(content) {
  const raw = String(content || '')
  const plain = aiPlainText(raw)
  let title = ''
  for (const line of raw.split('\n')) {
    const m = line.trim().match(/^#{1,6}\s+(.+)$/)
    if (m) { title = m[1].replace(/[*_`]+/g, '').trim(); break }
  }
  if (!title) {
    const first = plain.split(/[。！？\n]/).find(s => s.trim()) || ''
    title = first.trim().slice(0, 30) || 'AI 长文'
  }
  if (title.length > 50) title = title.slice(0, 50)
  // 摘录跳过标题本身，从正文开头取
  let excerpt = plain
  if (excerpt.startsWith(title)) excerpt = excerpt.slice(title.length).trim()
  if (excerpt.length > 120) excerpt = excerpt.slice(0, 120).trimEnd() + '…'
  return { title, chars: plain.length, excerpt }
}

// 卡片状态行：生成中（字数实时涨）/已完成/没生成完/已停止
export function longDocStatus(m) {
  const chars = aiPlainText(m?.content).length
  if (m?.stream) return `生成中 · 已生成 ${chars} 字`
  if (m?.stopped) return `已停止 · 共 ${chars} 字`
  if (m?.failed) return `没生成完 · 已出 ${chars} 字，可重试`
  return `已完成 · 共 ${chars} 字`
}
