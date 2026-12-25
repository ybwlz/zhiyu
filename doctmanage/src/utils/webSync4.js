// 网站版第四片纯函数：商城分类/商品状态、隐私行、搜索设置过滤。
// 分类口径与 App 商城一致（全部/主题/装扮/宠物/权益）。
export const MALL_CATEGORIES = ['全部', '主题', '装扮', '宠物', '权益']

export function inMallCategory(g, cat) {
  switch (cat) {
    case '全部': return true
    case '主题': return g.type === 'theme'
    case '装扮': return g.type === 'avatar_frame' || g.type === 'badge'
    case '宠物': return g.type === 'pet'
    case '权益': return ['ai_quota', 'pin', 'storage'].includes(g.type)
    default: return true
  }
}

const REPEATABLE = ['ai_quota', 'pin', 'storage']

// 商品卡按钮：使用中 / 装备 / 已拥有 / 知屿币不足 / 价格购买
export function goodsAction(g, balance, currentThemeId) {
  const equipped = g.type === 'theme'
    ? currentThemeId === String(g.sku || '').split(':').pop()
    : !!g.equipped
  if (equipped) return { key: 'equipped', label: '使用中', disabled: false }
  if (g.owned && !REPEATABLE.includes(g.type)) {
    if (g.type === 'theme' || g.type === 'avatar_frame') return { key: 'equip', label: '装备', disabled: false }
    return { key: 'owned', label: '已拥有', disabled: true }
  }
  if ((balance || 0) < (g.cost || 0)) return { key: 'poor', label: '知屿币不足', disabled: true }
  return { key: 'buy', label: `${g.cost} 知屿币`, disabled: false }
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
  return { all: '所有人', followers: '我关注的人', none: '不接收私信' }[v] || '所有人'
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
  if (g?.type === 'avatar_frame' || g?.type === 'badge') return { kind: 'frame', icon: 'award' }
  if (g?.type === 'ai_quota') return { kind: 'quota', icon: 'sparkles' }
  if (g?.type === 'pin') return { kind: 'pin', icon: 'pin' }
  if (g?.type === 'storage') return { kind: 'storage', icon: 'book' }
  if (g?.type === 'pet') return { kind: 'pet', icon: 'smile' }
  return { kind: 'generic', icon: 'coin' }
}
