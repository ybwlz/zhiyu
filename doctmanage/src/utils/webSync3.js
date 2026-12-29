// 网站版第三片纯函数：MCP管理/任务中心/成就/专注的中文标签与格式化（可单测）。
export const mcpStatusLabel = (s) => ({ active: '使用中', revoked: '已撤销', expired: '已过期' }[s] || s || '—')
export const permLabel = (k) => ({ read: '只读', draft: '可建草稿', publish: '可发布', pets_submit: '可提交宠物' }[k] || k)
export const achCategoryLabel = (c) => ({ reading: '阅读', writing: '写作', focus: '专注', social: '社交', series: '合集' }[c] || '其他')
export const rewardStateLabel = (s) => ({ claimable: '可领取', claimed: '已领取', none: '未达成', locked: '未达成', pending: '待领取' }[s] || '—')
export const taskStatusLabel = (s) => ({ pending: '排队中', running: '进行中', done: '已完成', failed: '失败了', error: '失败了' }[s] || s || '—')
export function fmtMinutes(m) {
  m = Math.max(0, Math.round(Number(m) || 0))
  if (m < 60) return `${m} 分钟`
  const h = Math.floor(m / 60), r = m % 60
  return r ? `${h} 小时 ${r} 分` : `${h} 小时`
}
export const bestHourLabel = (b) => (!b || b.start_hour == null || b.end_hour == null) ? '还没有专注记录' : `${b.start_hour}:00–${b.end_hour}:00`
export const errMsg = (e, d) => e?.response?.data?.error?.message || e?.response?.data?.error || d
