import { t as tr } from '../i18n/index.js'
import { classifyNetError } from './netState.js'

// 后端错误码翻成人话：server_error / not_found / empty_draft 这类原始枚举
// 绝不直接显示给用户；后端已经说人话的（中文）原样保留。
// 超时/断网/服务器错分开说（见 netState）：超时不能说成「网络断了」，
// 更不能断言没生效。
const CODE_TEXT = {
  server_error: '服务器开小差了，稍后再试',
  not_found: '没找到，可能已经被删掉或处理过了',
  empty_draft: '这篇草稿还是空的，写点内容再完成',
  unauthorized: '登录过期了，重新登录再试',
  forbidden: '没有权限做这件事',
}
export function humanError(e, fallback) {
  const raw = e?.response?.data?.error
  const msg = typeof raw === 'string' ? raw : raw?.message
  if (msg && CODE_TEXT[msg]) return tr(CODE_TEXT[msg])
  // 纯英文下划线代码一律不露，换成兜底人话
  if (msg && /^[a-z][a-z0-9_]*$/.test(msg)) return fallback
  if (msg) return tr(msg)
  const kind = classifyNetError(e)
  if (kind === 'timeout') return tr('等太久没等到回应，结果没确认成，可能已经生效了，刷新看看')
  if (kind === 'offline') return tr('连不上服务器，可能是网络断了，恢复后会自动刷新')
  if (kind === 'server') return tr('服务器开小差了，稍后再试')
  return fallback
}
