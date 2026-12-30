// 消息通知文案：桌面顶栏 / 手机顶栏 / 桌面侧栏共用一份。
// 以前后两处各写一份且都漏类型：回复、合集新章、订阅更新、引用
// 在手机上直接把 extra 的原始 JSON 显示给用户看，桌面只会说「有新动态」。
// 后端 /api/notifications 回的字段：nickname/username（触发者）、doc_title、extra(JSON 串)。
import { t } from '../i18n/index.js'
export function parseExtra(n) {
  try { return JSON.parse(n?.extra || '{}') || {} } catch (e) { return {} }
}

// 长标题/长昵称截断带省略号：系统通知标题此前不截，一条 200 字标题
// 能把整行撑成一堵墙；截了要明说截了（…），不装作标题就这么长。
const clip = (v, n) => { const t = String(v || ''); return t.length > n ? t.slice(0, n) + '…' : t }

export function notiText(n) {
  if (!n) return ''
  const who = clip(n.nickname || n.username || t('有人'), 16)
  const title = clip(n.doc_title, 16)
  const e = parseExtra(n)
  const q = (x) => (x ? t('「{title}」', { title: x }) : '')
  switch (n.type) {
    case 'like': return t('{who} 点赞了你的笔记{title}', { who, title: q(title) })
    case 'favorite': return t('{who} 收藏了你的笔记{title}', { who, title: q(title) })
    case 'comment': return t('{who} 评论了你的笔记{title}', { who, title: q(title) })
    case 'reply': return t('{who} 回复了你的评论{title}', { who, title: title ? t('（在「{title}」下）', { title }) : '' })
    case 'mention': return e.kind === 'group'
      ? t('{who} 在群聊{group}里 @了你', { who, group: q(clip(e.group_name, 16)) })
      : t('{who} 在评论里 @了你{title}', { who, title: title ? t('（在「{title}」下）', { title }) : '' })
    case 'friend_request': return t('{who} 请求添加你为好友', { who })
    case 'friend_accepted': return t('{who} 通过了你的好友申请', { who })
    case 'follow': return t('{who} 关注了你', { who })
    case 'message': return e.kind === 'voice'
      ? t('{who} 给你发来一条语音 [语音]{dur}', { who, dur: e.duration ? t(' {n}秒', { n: e.duration }) : '' })
      : t('{who} 给你发来一条消息', { who })
    case 'series_update': return t('你追更的合集「{title}」更新了{chapter}', { title: clip(e.series_title, 16), chapter: e.chapter_title ? t('：{chapter}', { chapter: clip(e.chapter_title, 20) }) : '' })
    case 'doc_update': return t('{who} 更新了你订阅的笔记{title}', { who, title: q(clip(e.doc_title || title, 16)) })
    case 'doc_cited': return t('{who} 在「{title}」里引用了你的笔记', { who, title: clip(e.from_title || t('一篇笔记'), 16) })
    case 'digest': return t('每日摘要已生成')
    case 'import_done': return t('导入好了{title}，点开看看', { title: q(clip(e.title || title, 20)) })
    case 'import_failed': return t('导入没成{title}，去任务中心看原因', { title: q(clip(e.title, 20)) })
    case 'admin_notice': return clip(e.title, 40) || t('系统通知')
    case 'admin_coins': return e.kind === 'deduct' || (e.amount || 0) < 0
      ? t('管理员扣除了你 {n} 知屿币', { n: Math.abs(e.amount || 0) })
      : t('站长给你发放了 {n} 知屿币', { n: e.amount || 0 })
    case 'redeem': return t('兑换码兑换成功，获得 {n} 知屿币', { n: e.amount || 0 })
    default: return t('{who} 有新动态', { who })
  }
}

// 展开详情（系统通知正文 / 发币留言）：只对这几类有意义，其余返回空串
export function notiDetail(n) {
  const e = parseExtra(n)
  if (n?.type === 'admin_notice') return e.content || ''
  if (n?.type === 'admin_coins') return e.kind === 'deduct' || (e.amount || 0) < 0
    ? t('管理员扣除了你 {n} 知屿币', { n: Math.abs(e.amount || 0) }) + (e.note ? t('，原因：{note}', { note: e.note }) : '')
    : t('站长给你发放了 {n} 知屿币', { n: e.amount || 0 }) + (e.note ? t('，并给你留言：{note}', { note: e.note }) : '')
  if (n?.type === 'redeem') return t('兑换码兑换成功，获得 {n} 知屿币', { n: e.amount || 0 })
  if (n?.type === 'import_failed') return e.error ? t('没成的原因：{err}', { err: e.error }) : ''
  if (n?.type === 'digest') return typeof n.extra === 'string' && !n.extra.startsWith('{') ? n.extra : ''
  return ''
}

export const notiIcon = (t2) => ({
  like: 'like', favorite: 'star', comment: 'chat', reply: 'chat', mention: 'chat',
  friend_request: 'smile', friend_accepted: 'smile', follow: 'users', message: 'mail', series_update: 'book',
  doc_update: 'refresh', doc_cited: 'link', digest: 'bot',
  admin_notice: 'megaphone', admin_coins: 'coin', redeem: 'ticket',
  import_done: 'check', import_failed: 'alert-triangle',
}[t2] || 'bell')

// 通知时间：今年显月日时分，往年带年份（只切 slice(5,16) 会把去年的看成今年的）
export function notiTime(s) {
  const str = String(s || '')
  if (str.length < 16) return str
  const year = str.slice(0, 4)
  return year === String(new Date().getFullYear()) ? str.slice(5, 16) : str.slice(0, 16)
}

// 通知点开去哪：通知中心与三个小面板共用一份，不再各写一份走偏
//（改前小面板点群聊 @ 跳作者主页、评论 @ 不定位评论）。
// 回 null = 没有可去的地方（系统类展开看、或对应内容已经不在了），
// 调用方明说，不许乱跳到作者主页装没事。
export function notiTarget(n) {
  if (!n) return null
  if (['digest', 'admin_notice', 'admin_coins', 'redeem'].includes(n.type)) return null
  const e = parseExtra(n)
  // 导入失败去任务中心看原因/重试；导入好了有笔记走下面笔记分支，
  // 笔记没了也回任务中心，不装失效
  if (n.type === 'import_failed') return '/zhiyu/tasks'
  if (n.type === 'import_done' && !n.doc_id) return '/zhiyu/tasks'
  if (n.type === 'mention' && e.kind === 'group' && e.group_id) {
    // 带 message_id 直达定位那条群消息（不在最新页往前翻+高亮，找不到明说）；
    // 旧通知没带 id 就只进群，不乱定位
    return '/zhiyu/messages?group=' + e.group_id + (e.message_id ? '&msg=' + e.message_id : '')
  }
  if (n.type === 'message') {
    const who = n.actor_public_id || n.actor_id
    return who ? '/zhiyu/messages?with=' + who : '/zhiyu/messages'
  }
  if (n.doc_id && (n.public_id || n.doc_title)) {
    // 评论/回复/@提醒都定位到评论区，带 comment_id 时再定位到那一条；
    // 笔记转私密后后端不再给标题/public_id，这里回 null 由调用方明说。
    const focus = ['comment', 'reply', 'mention'].includes(n.type) ? 'comment' : n.type
    return '/zhiyu/notes/' + (n.public_id || n.doc_id) + '?focus=' + focus
      + (e.comment_id ? '&comment=' + e.comment_id : '')
  }
  // 本该带笔记的通知没了笔记（转私密/已删）：明说失效，不跳作者主页
  if (n.doc_id || ['comment', 'reply', 'mention', 'like', 'favorite'].includes(n.type)) return null
  if (n.type === 'friend_request') return '/zhiyu/friends?tab=friends'
  if (n.actor_public_id || n.actor_id) return '/zhiyu/user/' + (n.actor_public_id || n.actor_id)
  return null
}
