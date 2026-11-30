// 全局提示（toast）单例：同一条提示 3 秒内只弹一次；弹新提示前先清掉旧的，
// 避免“已是最新版本”这类提示被连点/重复触发时叠十几个遮住页面
// （2026-11-30 用户截图：设置-关于-检查更新点了之后满屏都是“已是最新版本”）。
// 手机/PC/网页三端共用这一份；Settings 检查更新、以及今后新增的提示都走这里，
// 不要直接调 ElMessage.success/error（直接调的仍受 main.js 里 message: { max: 1, grouping: true } 兜底）。
import { ElMessage } from 'element-plus'

const DEDUP_MS = 3000
let lastKey = ''
let lastAt = 0

function show(type, message, options = {}) {
  const msg = String(message ?? '')
  const key = type + ':' + msg
  const now = Date.now()
  // 相同提示 3 秒内只弹一次
  if (key === lastKey && now - lastAt < DEDUP_MS) return null
  lastKey = key
  lastAt = now
  // 弹新提示前先清掉旧的，不叠加
  ElMessage.closeAll()
  return ElMessage({ type, message: msg, duration: 3000, customClass: 'zhiyu-toast', ...options })
}

export const toast = {
  success: (msg, options) => show('success', msg, options),
  error: (msg, options) => show('error', msg, options),
  warning: (msg, options) => show('warning', msg, options),
  info: (msg, options) => show('info', msg, options),
}
export default toast
