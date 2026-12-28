// 消息通知文案：桌面顶栏 / 手机顶栏 / 桌面侧栏共用一份。
// 以前后两处各写一份且都漏类型：回复、合集新章、订阅更新、引用
// 在手机上直接把 extra 的原始 JSON 显示给用户看，桌面只会说「有新动态」。
// 后端 /api/notifications 回的字段：nickname/username（触发者）、doc_title、extra(JSON 串)。
export function parseExtra(n) {
  try { return JSON.parse(n?.extra || '{}') || {} } catch (e) { return {} }
}

export function notiText(n) {
  if (!n) return ''
  const who = n.nickname || n.username || '有人'
  const title = (n.doc_title || '').slice(0, 16)
  const e = parseExtra(n)
  switch (n.type) {
    case 'like': return `${who} 点赞了你的笔记${title ? `「${title}」` : ''}`
    case 'favorite': return `${who} 收藏了你的笔记${title ? `「${title}」` : ''}`
    case 'comment': return `${who} 评论了你的笔记${title ? `「${title}」` : ''}`
    case 'reply': return `${who} 回复了你的评论${title ? `（在「${title}」下）` : ''}`
    case 'mention': return e.kind === 'group'
      ? `${who} 在群聊里 @了你`
      : `${who} 在评论里 @了你${title ? `（在「${title}」下）` : ''}`
    case 'friend_request': return `${who} 请求添加你为好友`
    case 'friend_accepted': return `${who} 通过了你的好友申请`
    case 'follow': return `${who} 关注了你`
    case 'message': return e.kind === 'voice'
      ? `${who} 给你发来一条语音 [语音]${e.duration ? ' ' + e.duration + '秒' : ''}`
      : `${who} 给你发来一条消息`
    case 'series_update': return `你追更的合集「${(e.series_title || '').slice(0, 16)}」更新了${e.chapter_title ? `：${String(e.chapter_title).slice(0, 20)}` : ''}`
    case 'doc_update': return `${who} 更新了你订阅的笔记${(e.doc_title || title) ? `「${String(e.doc_title || title).slice(0, 16)}」` : ''}`
    case 'doc_cited': return `${who} 在「${String(e.from_title || '一篇笔记').slice(0, 16)}」里引用了你的笔记`
    case 'digest': return '每日摘要已生成'
    case 'admin_notice': return e.title || '系统通知'
    case 'admin_coins': return e.kind === 'deduct' || (e.amount || 0) < 0
      ? `管理员扣除了你 ${Math.abs(e.amount || 0)} 知屿币`
      : `站长给你发放了 ${e.amount || 0} 知屿币`
    case 'redeem': return `兑换码兑换成功，获得 ${e.amount || 0} 知屿币`
    default: return `${who} 有新动态`
  }
}

// 展开详情（系统通知正文 / 发币留言）：只对这几类有意义，其余返回空串
export function notiDetail(n) {
  const e = parseExtra(n)
  if (n?.type === 'admin_notice') return e.content || ''
  if (n?.type === 'admin_coins') return e.kind === 'deduct' || (e.amount || 0) < 0
    ? `管理员扣除了你 ${Math.abs(e.amount || 0)} 知屿币${e.note ? '，原因：' + e.note : ''}`
    : `站长给你发放了 ${e.amount || 0} 知屿币${e.note ? '，并给你留言：' + e.note : ''}`
  if (n?.type === 'redeem') return `兑换码兑换成功，获得 ${e.amount || 0} 知屿币`
  if (n?.type === 'digest') return typeof n.extra === 'string' && !n.extra.startsWith('{') ? n.extra : ''
  return ''
}

export const notiIcon = (t) => ({
  like: 'like', favorite: 'star', comment: 'chat', reply: 'chat', mention: 'chat',
  friend_request: 'smile', friend_accepted: 'smile', follow: 'users', message: 'mail', series_update: 'book',
  doc_update: 'refresh', doc_cited: 'link', digest: 'bot',
  admin_notice: 'megaphone', admin_coins: 'coin', redeem: 'ticket',
}[t] || 'bell')

// 通知时间：今年显月日时分，往年带年份（只切 slice(5,16) 会把去年的看成今年的）
export function notiTime(s) {
  const str = String(s || '')
  if (str.length < 16) return str
  const year = str.slice(0, 4)
  return year === String(new Date().getFullYear()) ? str.slice(5, 16) : str.slice(0, 16)
}
