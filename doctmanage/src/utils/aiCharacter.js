// ── AI 虚拟形象：定义 + 选择存取 ──
// 形象选择按用户区分存：key = 'zhiyu_ai_character_' + 用户 id，
// 用户 id 从 localStorage 的 kb_user 里读（读不到就是 'guest'）。
// 这样换号/退出后绝不会把上一个用户的选择串到下一个用户。
export const AI_CHARACTER_EVENT = 'zhiyu-ai-character'

export const CHARACTERS = [
  { id: 'island', name: '小屿', desc: '奶油小岛 · 绿芽' },
  { id: 'boat', name: '小舟', desc: '小木船 · 随波' },
  { id: 'lighthouse', name: '小灯塔', desc: '礁石灯塔 · 暖光' },
  { id: 'book', name: '小书', desc: '翻开的书 · 书签' },
]

const KEY_PREFIX = 'zhiyu_ai_character_'

function currentUserId() {
  try {
    const u = JSON.parse(localStorage.getItem('kb_user') || 'null')
    const id = u && (u.id ?? u.public_id)
    return id === undefined || id === null || id === '' ? 'guest' : String(id)
  } catch (e) {
    return 'guest'
  }
}

function storageKey() {
  return KEY_PREFIX + currentUserId()
}

export function getAiCharacter() {
  try {
    const v = localStorage.getItem(storageKey())
    return CHARACTERS.some((c) => c.id === v) ? v : 'island'
  } catch (e) {
    return 'island'
  }
}

export function setAiCharacter(id) {
  if (!CHARACTERS.some((c) => c.id === id)) return false
  try {
    localStorage.setItem(storageKey(), id)
  } catch (e) {
    /* 写盘失败也不打扰用户：只影响本次选择 */
  }
  // 通知同页已挂载的 AiAvatar 实例即时换形象（不用等刷新/重挂）
  try {
    window.dispatchEvent(new CustomEvent(AI_CHARACTER_EVENT, { detail: { id } }))
  } catch (e) {}
  return true
}
