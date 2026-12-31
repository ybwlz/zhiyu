import { t as tr } from '../i18n/index.js'
import { humanError } from './humanError.js'
// 网站版第三片纯函数：MCP管理/任务中心/成就/专注的中文标签与格式化（可单测）。
export const mcpStatusLabel = (s) => ({ active: tr('使用中'), revoked: tr('已撤销'), expired: tr('已过期') }[s] || s || '—')
export const permLabel = (k) => ({ read: tr('只读'), draft: tr('可建草稿'), publish: tr('可发布'), pets_submit: tr('可提交宠物') }[k] || k)
export const achCategoryLabel = (c) => ({ reading: tr('阅读'), writing: tr('写作'), focus: tr('专注'), social: tr('社交'), series: tr('合集') }[c] || tr('其他'))
export const rewardStateLabel = (s) => ({ claimable: tr('可领取'), claimed: tr('已领取'), none: tr('未达成'), locked: tr('未达成'), pending: tr('待领取') }[s] || '—')
export const taskStatusLabel = (s) => ({ pending: tr('排队中'), running: tr('进行中'), done: tr('已完成'), failed: tr('失败了'), error: tr('失败了') }[s] || s || '—')
export function fmtMinutes(m) {
  m = Math.max(0, Math.round(Number(m) || 0))
  if (m < 60) return tr('{a} 分钟', { a: m })
  const h = Math.floor(m / 60), r = m % 60
  return r ? tr('{a} 小时 {b} 分', { a: h, b: r }) : tr('{a} 小时', { a: h })
}
export const bestHourLabel = (b) => (!b || b.start_hour == null || b.end_hour == null) ? tr('还没有专注记录') : `${b.start_hour}:00–${b.end_hour}:00`
// 错误文案统一走 humanError：错误码翻人话、英文模式查服务端词典、
// 超时/断网分开说（此前直读 error 原文，英文档漏中文、server_error 露码）
export const errMsg = (e, d) => humanError(e, d)
