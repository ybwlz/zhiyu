import { t as tr } from '../i18n/index.js'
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
  if (!t) return tr('时间没记上')
  const d = new Date(t * 1000)
  const p = (n) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`
}

export function durationLabel(sec) {
  const t = Math.max(0, Math.floor(num(sec)))
  if (t < 1) return tr('用时不到 1 秒')
  if (t < 60) return tr('用时 {a} 秒', { a: t })
  const m = Math.floor(t / 60)
  const r = t % 60
  return r ? tr('用时 {a} 分 {b} 秒', { a: m, b: r }) : tr('用时 {a} 分钟', { a: m })
}

export function sessionSummary(s) {
  const base = tr('共 {a} 题 · 答了 {b} 题 · 答对 {c} 题 · {d}', { a: num(s?.total_count), b: num(s?.answered_count), c: num(s?.correct_count), d: durationLabel(s?.duration_sec) })
  // 整卷场次有总分：主观题占大头时答对数代表不了成绩，明说得分
  if (s?.total_score != null && Number(s.total_score) > 0) {
    const fmt = (v) => {
      const n = Number(v) || 0
      return Number.isInteger(n) ? String(n) : String(Math.round(n * 100) / 100)
    }
    return base + tr(' · 得分 {a}/{b}', { a: fmt(s.score), b: fmt(s.total_score) })
  }
  return base
}

export function normalizeDetailItems(data) {
  const rows = Array.isArray(data?.items) ? data.items : []
  return rows.filter((r) => r && Number.isInteger(Number(r.attempt_id)) && Number(r.attempt_id) > 0)
}

export function verdictLabel(item) {
  if (item?.correct === true) return tr('答对了')
  if (item?.correct === false) return tr('答错了')
  return tr('还没判分')
}

export function givenLabel(item) {
  const g = item?.given_answer
  if (g == null || g === '') return tr('没写文字作答')
  if (Array.isArray(g)) return g.length ? g.join('、') : tr('没写文字作答')
  if (typeof g === 'object') {
    if ('self_rated' in g) return g.self_rated ? tr('自评答对') : tr('自评没答对')
    return tr('没写文字作答')
  }
  return String(g)
}

export function inkNote(item) {
  return item?.has_ink ? tr('这题有手写笔画，网站上看不了，去 App 的考试记录里看') : ''
}

export function examHistoryErrorMsg(status, serverError) {
  if (status === 404) return tr('这场考试不存在了，可能已经被删掉')
  const detail = String(serverError || '').trim()
  return detail ? tr('考试记录没加载出来：{a}，请重试', { a: detail }) : tr('考试记录没加载出来，请重试')
}
