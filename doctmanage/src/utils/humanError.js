// 后端错误码翻成人话：server_error / not_found / empty_draft 这类原始枚举
// 绝不直接显示给用户；后端已经说人话的（中文）原样保留。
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
  if (msg && CODE_TEXT[msg]) return CODE_TEXT[msg]
  // 纯英文下划线代码一律不露，换成兜底人话
  if (msg && /^[a-z][a-z0-9_]*$/.test(msg)) return fallback
  if (msg) return msg
  if (!e?.response) return '网络好像断了，检查一下再试'
  return fallback
}
