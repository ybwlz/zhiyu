// 网站版考试记录纯函数（可单测）。
// 后端零改动：GET /api/questions/exam-sessions（本人倒序列表）
// + GET /api/questions/exam-sessions/:id（逐题回看）。手写笔画网站不渲染，
// 如实明说在 App 里看，不假装能看。

const num = (v) => (Number.isFinite(Number(v)) ? Number(v) : 0)

export function normalizeSessions(data) {
  const rows = Array.isArray(data?.items) ? data.items : []
  return rows.filter((r) => r && Number.isInteger(Number(r.session_id)) && Number(r.session_id) > 0)
}

export function sessionWhen(s) {
  const t = num(s?.created_at)
  if (!t) return '时间没记上'
  const d = new Date(t * 1000)
  const p = (n) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`
}

export function durationLabel(sec) {
  const t = Math.max(0, Math.floor(num(sec)))
  if (t < 1) return '用时不到 1 秒'
  if (t < 60) return `用时 ${t} 秒`
  const m = Math.floor(t / 60)
  const r = t % 60
  return r ? `用时 ${m} 分 ${r} 秒` : `用时 ${m} 分钟`
}

export function sessionSummary(s) {
  return `共 ${num(s?.total_count)} 题 · 答了 ${num(s?.answered_count)} 题 · 答对 ${num(s?.correct_count)} 题 · ${durationLabel(s?.duration_sec)}`
}

export function normalizeDetailItems(data) {
  const rows = Array.isArray(data?.items) ? data.items : []
  return rows.filter((r) => r && Number.isInteger(Number(r.attempt_id)) && Number(r.attempt_id) > 0)
}

export function verdictLabel(item) {
  if (item?.correct === true) return '答对了'
  if (item?.correct === false) return '答错了'
  return '还没判分'
}

export function givenLabel(item) {
  const g = item?.given_answer
  if (g == null || g === '') return '没写文字作答'
  if (Array.isArray(g)) return g.length ? g.join('、') : '没写文字作答'
  if (typeof g === 'object') {
    if ('self_rated' in g) return g.self_rated ? '自评答对' : '自评没答对'
    return '没写文字作答'
  }
  return String(g)
}

export function inkNote(item) {
  return item?.has_ink ? '这题有手写笔画，网站上看不了，去 App 的考试记录里看' : ''
}

export function examHistoryErrorMsg(status, serverError) {
  if (status === 404) return '这场考试不存在了，可能已经被删掉'
  const detail = String(serverError || '').trim()
  return detail ? `考试记录没加载出来：${detail}，请重试` : '考试记录没加载出来，请重试'
}
