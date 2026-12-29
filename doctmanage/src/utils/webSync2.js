// 网站版第二片纯逻辑：合集/宠物/题库入口页共用（可单测，不碰 DOM）。
export function qtypeLabel(t) {
  return {
    single: '单选', multiple: '多选', blank: '填空', judge: '判断',
    essay: '简答', discussion: '论述', calculation: '计算', proof: '证明',
    material: '材料分析', translation: '翻译', outline: '作文提纲',
  }[t] || '题目'
}
export const SUBJECTIVE_QTYPES = ['essay', 'discussion', 'calculation', 'proof', 'material', 'translation', 'outline']
export function formatAnswer(qtype, answer) {
  if (qtype === 'judge' && typeof answer === 'boolean') return answer ? '对' : '错'
  if (answer == null || answer === '') return '—'
  if (Array.isArray(answer)) return answer.join(qtype === 'blank' ? ' / ' : '、') || '—'
  return String(answer)
}
// 作答提交形状与后端 _grade 对齐：single 字符串、multiple 数组、blank 字符串、
// judge 布尔、主观题自评或写答案让 AI 判（ai_grade）。
export function buildGiven(qtype, { picked, text, selfRated, aiGrade } = {}) {
  if (SUBJECTIVE_QTYPES.includes(qtype)) {
    if (aiGrade) return { given_answer: String(text || '').trim(), ai_grade: true }
    // 自评也带上写好的答案文本，后端一并存，作答记录里不丢
    const t = String(text || '').trim()
    return t ? { self_rated: !!selfRated, given_answer: t } : { self_rated: !!selfRated }
  }
  if (qtype === 'judge') return { given_answer: picked === true }
  if (qtype === 'multiple') return { given_answer: [...(picked || [])].sort() }
  if (qtype === 'blank') return { given_answer: String(text || '').trim() }
  return { given_answer: picked || '' }
}
export function petStageLabel(stage) {
  return { 1: '幼年', 2: '成长', 3: '成熟' }[stage] || '幼年'
}
export function seriesMeta(s) {
  const base = `共 ${s?.chapter_count || 0} 篇`
  const author = s?.author_nickname || s?.author_username
  return author ? `${base} · ${author}` : base
}
// 合集搜索失败时的前端回退（正常走后端 /series?q= 真搜索，含章节
// 标题/正文）：只拿已拉到的最近合集按标题/简介/作者/章节科目匹配。
// 边界：不搜章节正文、更老的合集不在里面——所以回退时页面必须明说。
export function matchSeries(seriesItems, query) {
  const q = String(query || '').trim().toLowerCase()
  if (!q) return []
  const terms = q.split(/\s+/).filter(Boolean)
  return (seriesItems || []).filter((s) => {
    const hay = [s?.title, s?.description, s?.author_nickname, s?.author_username,
      ...(Array.isArray(s?.chapter_types) ? s.chapter_types : [])]
      .filter(Boolean).join(' ').toLowerCase()
    return terms.every((t) => hay.includes(t))
  })
}
