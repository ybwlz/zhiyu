// 消息转发/多选与发送幂等（网页消息五走 2027-01-01）。
// client_msg_id：每条新消息一个编号，发送失败点重发复用同一个，
// 后端认重不落第二行（弱网响应丢了也不会发两条一模一样的）。

export function newClientMsgId() {
  const c = globalThis.crypto
  if (c && c.randomUUID) return c.randomUUID().replace(/-/g, '')
  let s = ''
  for (let i = 0; i < 24; i++) {
    s += 'abcdefghijklmnopqrstuvwxyz0123456789'[Math.floor(Math.random() * 36)]
  }
  return s
}

// 能不能转发：撤回/发送中/失败的不能；语音只能转自己录的
// （后端只认自己上传的语音，转发别人的会被拒，入口先拦明说）；
// 文件要有附件，文字/图片要有正文。
export function isForwardable(m, meId) {
  if (!m || m._tmp || m._failed || m._local) return false
  if (m.kind === 'recalled') return false
  if (m.kind === 'voice') {
    const mine = m.mine || (meId != null && m.sender_id === meId)
    return !!(mine && m.attachment && m.attachment.url)
  }
  if (m.kind === 'file') return !!(m.attachment && m.attachment.url)
  return !!String(m.content || '').trim()
}

// 转发载荷：只带后端认的字段，附件多余字段不带过去
// （签名参数后端会剥，这里原样带 url 即可）。
export function forwardPayload(m) {
  if (m.kind === 'file' || m.kind === 'voice') {
    const a = m.attachment || {}
    const att = { url: a.url, name: a.name, size: a.size, mime: a.mime || '' }
    if (m.kind === 'voice') att.duration = a.duration
    return { kind: m.kind, attachment: att }
  }
  return { content: m.content }
}

export function toggleSelected(list, id) {
  return list.includes(id) ? list.filter(x => x !== id) : [...list, id]
}
