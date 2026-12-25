// 网站版第二片纯逻辑：合集/宠物/题库入口页共用（可单测，不碰 DOM）。
export function qtypeLabel(t) {
  return { single: '单选', multiple: '多选', blank: '填空', essay: '简答' }[t] || '题目'
}
export function formatAnswer(qtype, answer) {
  if (answer == null || answer === '') return '—'
  if (Array.isArray(answer)) return answer.join(qtype === 'blank' ? ' / ' : '、') || '—'
  return String(answer)
}
// 作答提交形状与后端 _grade 对齐：single 字符串、multiple 数组、blank 字符串、essay 自评。
export function buildGiven(qtype, { picked, text, selfRated } = {}) {
  if (qtype === 'essay') return { self_rated: !!selfRated }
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
// 搜索合集优先（App 定案）：合集没有全文搜索接口，前端拿已拉到的合集列表
// （/series 最近 50 本）按标题/简介/作者/章节科目匹配，整本排在单篇前面。
// 边界：只匹配合集本体信息，不搜章节正文；50 本之外的老合集搜不到。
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
