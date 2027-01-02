// 网站版第四片纯函数：商城分类/商品状态、隐私行、搜索设置过滤。
// 分类口径与 App 商城一致（全部/主题/装扮/宠物/权益）。
import { t } from '../i18n/index.js'
export const MALL_CATEGORIES = ['全部', '主题', '装扮', '宠物', '权益']

export function inMallCategory(g, cat) {
  switch (cat) {
    case '全部': return true
    case '主题': return g.type === 'theme'
    case '装扮': return g.type === 'avatar_frame' || g.type === 'badge' || g.type === 'nav_style'
    case '宠物': return g.type === 'pet'
    case '权益': return ['ai_quota', 'pin', 'storage'].includes(g.type)
    default: return true
  }
}

const REPEATABLE = ['ai_quota', 'pin', 'storage']

// 商品卡按钮：使用中 / 装备 / 已拥有 / 知屿币不足 / 购买（价格在卡片价格行标一次，按钮不重复）
export function goodsAction(g, balance, currentThemeId, currentNavStyleId) {
  const equipped = g.type === 'theme'
    ? currentThemeId === String(g.sku || '').split(':').pop()
    : g.type === 'nav_style'
      ? currentNavStyleId === String(g.sku || '').split(':').pop()
      : !!g.equipped
  if (equipped) return { key: 'equipped', label: t('使用中'), disabled: false }
  if (g.owned && !REPEATABLE.includes(g.type)) {
    if (['theme', 'avatar_frame', 'badge', 'nav_style'].includes(g.type)) return { key: 'equip', label: t('装备'), disabled: false }
    return { key: 'owned', label: t('已拥有'), disabled: true }
  }
  if ((balance || 0) < (g.cost || 0)) return { key: 'poor', label: t('还差 {p1} 知屿币', { p1: (g.cost || 0) - (balance || 0) }), disabled: true }
  return { key: 'buy', label: t('兑换'), disabled: false }
}

// 隐私开关行（后端 update-profile 真拦截的列，网站版补齐到与 App 一致）
export const PRIVACY_ROWS = [
  { key: 'profile_visible', label: '主页公开', hint: '关闭后别人打开你的主页看不到内容' },
  { key: 'likes_public', label: '点赞公开', hint: '关闭后别人看不到你点赞的笔记' },
  { key: 'favorites_public', label: '收藏公开', hint: '关闭后别人看不到你收藏的笔记' },
  { key: 'following_public', label: '关注列表公开', hint: '关闭后别人看不到你关注的人' },
  { key: 'annotations_public', label: '批注公开', hint: '关闭后你的书签批注只有自己能看' },
  { key: 'search_visible', label: '允许被搜索到', hint: '关闭后搜你的名字找不到你' },
  { key: 'online_visible', label: '在线状态可见', hint: '关闭后别人看不到你是否在线' },
  { key: 'read_receipts', label: '私信已读回执', hint: '关闭后对方看不到你读没读' },
]

export function dmLabel(v) {
  return { all: t('所有人'), followers: t('我关注的人'), none: t('不接收私信') }[v] || t('所有人')
}

// 搜索设置：按标题/说明过滤入口行
export function filterSettingsEntries(entries, q) {
  const k = String(q || '').trim()
  if (!k) return entries
  return entries.filter(e => (e.title + ' ' + (e.sub || '')).includes(k))
}

// 商城封面逐类场景（yao 12-14/15：不要金圆圈加符号、不要灰底单字，逐类做广告图式场景）
// kind 决定 Mall.vue 里的场景样式：主题类预览该主题真实配色，装扮类画头像框，权益类各有场景。
export function goodsCover(g) {
  const sku = String(g?.sku || '')
  if (g?.type === 'theme') {
    const id = sku.split(':').pop()
    if (['forest', 'sunset', 'deepsea'].includes(id)) return { kind: 'theme-' + id, icon: 'pen' }
    return { kind: 'theme-generic', icon: 'pen' }
  }
  // 头像框按款分封面：铜棕一圈铜线、鎏金双层金线（五走实测两卡同一只灰环分不清）
  if (g?.type === 'avatar_frame') return { kind: sku.endsWith(':gold') ? 'frame-gold' : 'frame-bronze', icon: 'award' }
  // 徽章是主页上的一枚奖章，和头像框的环不是一张图（复走发现两卡封面一模一样）
  if (g?.type === 'badge') return { kind: 'badge', icon: 'award' }
  if (g?.type === 'ai_quota') return { kind: 'quota', icon: 'sparkles' }
  if (g?.type === 'pin') return { kind: 'pin', icon: 'pin' }
  if (g?.type === 'storage') return { kind: 'storage', icon: 'book' }
  if (g?.type === 'pet') return { kind: 'pet', icon: 'smile' }
  // 导航样式：画一条迷你底栏场景（四款形态不同），不是金圆圈
  if (g?.type === 'nav_style') return { kind: 'nav-' + sku.split(':').pop(), icon: 'nav' }
  return { kind: 'generic', icon: 'coin' }
}

// 商品详情余额话：币够说兑换后剩多少，不够说还差多少
// （五走实测：币不够时详情写「兑换后剩 -890」）
export function detailBalanceText(g, balance, actionKey) {
  const cost = g?.cost || 0
  const have = balance || 0
  if (actionKey === 'poor') return t('你现在有 {balance}，还差 {p1} 知屿币。', { balance: have, p1: cost - have })
  if (actionKey === 'buy') return t('你现在有 {balance}，兑换后剩 {left}。', { balance: have, left: have - cost })
  return ''
}

// 宠物伙伴在商城货架上的按钮（接 /pet 真目录，不再恒空态跳宠物页）
export function petCompanionAction(c, adopted, balance) {
  if (c?.current) return { key: 'current', label: t('正在陪你'), disabled: true }
  if (c?.locked) {
    const cost = c.unlock_coins || 0
    if ((balance || 0) < cost) return { key: 'poor', label: t('还差 {p1} 知屿币', { p1: cost - (balance || 0) }), disabled: true }
    return { key: 'unlock', label: t('{p1} 知屿币解锁', { p1: cost }), disabled: false }
  }
  return { key: 'adopt', label: adopted ? t('换它陪你') : t('免费领养'), disabled: false }
}

// 我的物品直接装备/卸下（头像框/主题/徽章可装备卸下；扩容生效中，明说不给假按钮）
export function myItemAction(it, currentThemeId, currentNavStyleId) {
  const sku = String(it?.sku || '')
  if (sku.startsWith('avatar_frame:')) {
    return it.equipped
      ? { key: 'unequip', label: t('使用中 · 卸下'), disabled: false }
      : { key: 'equip', label: t('装备'), disabled: false }
  }
  if (sku.startsWith('theme:')) {
    return currentThemeId === sku.split(':').pop()
      ? { key: 'unequip', label: t('使用中 · 卸下'), disabled: false }
      : { key: 'equip', label: t('装备'), disabled: false }
  }
  if (sku.startsWith('badge:')) {
    return it.equipped
      ? { key: 'unequip', label: t('使用中 · 卸下'), disabled: false }
      : { key: 'equip', label: t('装备'), disabled: false }
  }
  if (sku.startsWith('nav_style:')) {
    return currentNavStyleId === sku.split(':').pop()
      ? { key: 'unequip', label: t('使用中 · 卸下'), disabled: false }
      : { key: 'equip', label: t('装备'), disabled: false }
  }
  if (sku.startsWith('storage')) return { key: 'active', label: t('生效中'), disabled: true }
  return { key: 'owned', label: t('已拥有'), disabled: true }
}

// 置顶整页选笔记：按标题搜
export function filterPinNotes(notes, q) {
  const k = String(q || '').trim()
  if (!k) return notes || []
  return (notes || []).filter(n => String(n.title || '').includes(k))
}

// 置顶提交按钮：没选禁用明说、币不足明说差多少、选好明说花费与时长
export function pinSubmitState(selected, cost, balance) {
  if (!selected) return { disabled: true, label: t('先选一篇公开笔记') }
  if ((balance || 0) < (cost || 0)) return { disabled: true, label: t('知屿币不足，还差 {p1}', { p1: (cost || 0) - (balance || 0) }) }
  return { disabled: false, label: t('花 {p1} 知屿币置顶 24 小时', { p1: cost }) }
}

// 伙伴货架跟商品货架同一套搜索/排序（复走发现：宠物分类下搜「团团」
// 仍列全部、排序不动，搜索框摆着不管用）。标价口径与卡片一致：
// 已解锁免费（0），锁着的按解锁价。
export function filterCompanions(catalog, query, sort) {
  const k = String(query || '').trim()
  let out = [...(catalog || [])]
  // 搜「宠物/伙伴/pet」也要找到货架（六走：名字种类里没这词，搜了个空）
  if (k) out = out.filter(c => ((c.default_name || '') + ' ' + (c.kind || '') + ' ' + (c.default_name_en || '') + ' ' + (c.kind_en || '') + ' ' + (c.species || '') + ' 宠物 伙伴 pet companion').toLowerCase().includes(k.toLowerCase()))
  const price = (c) => (c.locked ? (c.unlock_coins || 0) : 0)
  if (sort === 'price-asc') out.sort((a, b) => price(a) - price(b))
  if (sort === 'price-desc') out.sort((a, b) => price(b) - price(a))
  return out
}

// 赚币规则是真入口不是摆设：签到点下去就签，专注/发布去对应页；
// 被收藏这类没法主动做的只说明（null），不给假按钮。
export function earnRuleAction(rule) {
  const name = String(rule?.name || '')
  if (name.includes('签到')) return { key: 'checkin' }
  if (name.includes('专注')) return { key: 'route', path: '/zhiyu/focus' }
  if (name.includes('发布')) return { key: 'route', path: '/zhiyu/edit' }
  return null
}

// 搜分类词也要找到货：装扮=头像框/徽章/导航，权益=额度/置顶/扩容
// （六走：搜「装扮」空架，分类名不在商品名里）
const TYPE_KEYWORDS = {
  theme: '主题 theme', avatar_frame: '装扮 头像框 frame',
  badge: '装扮 徽章 badge', nav_style: '装扮 导航栏 导航 nav',
  ai_quota: '权益 额度 credits', pin: '权益 置顶 pin',
  storage: '权益 扩容 存储 storage', pet: '宠物 伙伴 pet',
}
// 商城货架：分类 + 按名字/说明搜 + 价格排序（default 保持后端上架顺序）
export function filterGoods(goods, cat, query, sort) {
  const k = String(query || '').trim()
  let out = (goods || []).filter(g => inMallCategory(g, cat))
  if (k) out = out.filter(g => (g.name + ' ' + (g.desc || '') + ' ' + (g.name_en || '') + ' ' + (g.desc_en || '') + ' ' + (TYPE_KEYWORDS[g.type] || '')).toLowerCase().includes(k.toLowerCase()))
  if (sort === 'price-asc') out = [...out].sort((a, b) => (a.cost || 0) - (b.cost || 0))
  if (sort === 'price-desc') out = [...out].sort((a, b) => (b.cost || 0) - (a.cost || 0))
  return out
}
