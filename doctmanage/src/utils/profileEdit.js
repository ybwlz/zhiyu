// 编辑资料/账号安全校验（网页与后端同口径：昵称 2–32、签名 ≤40、
// 简介 ≤200、ID 字母数字下划线 3–32）。返回空串=通过，否则人话原因。
import { t as tr } from '../i18n/index.js'
export function validateNickname(v) {
  const s = (v || '').trim()
  if (!s) return tr('昵称不能为空')
  if (s.length < 2) return tr('昵称至少 2 个字符')
  if (s.length > 32) return tr('昵称最多 32 个字符')
  return ''
}

export function validateBirthday(v) {
  const s = (v || '').trim()
  if (!s) return ''
  if (!/^\d{4}-\d{2}-\d{2}$/.test(s)) return tr('生日格式不对，重新选一下')
  const today = new Date()
  const t = today.getFullYear() + '-' + String(today.getMonth() + 1).padStart(2, '0') + '-' + String(today.getDate()).padStart(2, '0')
  if (s > t) return tr('生日不能晚于今天')
  if (s < '1900-01-01') return tr('生日年份太早了，核对一下')
  return ''
}

export function validateUsername(v) {
  const s = (v || '').trim()
  if (!s) return tr('先输入新 ID')
  if (s.length < 3 || s.length > 32) return tr('ID 要 3–32 位')
  if (!/^[A-Za-z0-9_]+$/.test(s)) return tr('ID 只能用字母、数字、下划线')
  return ''
}

export function validateEmail(v) {
  const s = (v || '').trim()
  if (!s) return tr('先填新邮箱')
  if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(s)) return tr('邮箱格式不正确')
  return ''
}

// 后端人话错误原样说；英文错误码（bad_request 等）不泄漏给用户，用兜底文案。
export function humanError(e, fallback) {
  const msg = e?.response?.data?.error || ''
  if (msg && /[\u4e00-\u9fff]/.test(msg)) return msg
  return fallback
}
