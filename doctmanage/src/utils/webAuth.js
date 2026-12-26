// 登录相关纯逻辑：安全回跳 + 凭证接口判定（2026-12-26 登录深走）。
// redirect 只认站内应用层地址：/zhiyu 或 /zhiyu/...，其余（站外、
// 协议相对 //、反斜杠、控制字符）一律回官网首页，防开放重定向。
export function safeRedirect(back) {
  if (typeof back !== 'string') return '/'
  if (back !== '/zhiyu' && !back.startsWith('/zhiyu/')) return '/'
  if (back.startsWith('/zhiyu//')) return '/'
  if (/[\\\u0000-\u001f\u007f]/.test(back)) return '/'
  if (/%(0[0-9a-f]|1[0-9a-f]|5c)/i.test(back)) return '/'
  return back
}

// 凭证类接口的 401/400 由登录页自己处理（账号或密码错误等），
// 不当「会话过期」全站踢人；其余接口 401 = 登录过期。
const CREDENTIAL_PATHS = [
  '/auth/login', '/auth/code-login', '/auth/register',
  '/auth/send-code', '/auth/reset-password', '/auth/captcha',
]
export function isCredentialUrl(url) {
  const u = String(url || '')
  return CREDENTIAL_PATHS.some(p => u.includes(p))
}

export const EMAIL_RULE = /^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$/
export const isEmail = (v) => EMAIL_RULE.test(String(v || '').trim())
