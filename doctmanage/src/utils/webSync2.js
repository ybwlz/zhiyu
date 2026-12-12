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
