// 导航栏样式（商城 nav_style:*，2026-12-30）：经典免费，四款付费买了才解锁。
// 与商城主题同口径：本地存着付费样式不等于拥有，拿到拥有清单后核一遍，
// 没买的回落经典（换账号/退出残留、手工改存储都不白嫖）。
// applyNavStyle 只改 <html data-nav-style>，手机底栏（MobileTabBar）按它换形态，
// 不刷新不跳页；桌面侧栏不受影响。
import { reactive } from 'vue'

const NAV_KEY = 'kb-nav-style'

export const NAV_STYLES = [
  { id: 'classic', label: '经典', label_en: 'Classic', desc: '平铺底栏，选中项带名字', desc_en: 'A flat bottom bar with the selected item named', sku: 'nav_style:classic' },
  { id: 'floating_island', label: '浮岛', label_en: 'Floating Island', desc: '底栏浮成一座小岛，选中项带名字', desc_en: 'The bottom bar floats like an island, with the selected item named', sku: 'nav_style:floating_island' },
  { id: 'ink_link', label: '墨滴相连', label_en: 'Ink Link', desc: '一滴墨在五个入口间流动相连', desc_en: 'A drop of ink flows between the five entries, linking them', sku: 'nav_style:ink_link' },
  { id: 'stretch_label', label: '伸缩标签', label_en: 'Stretch Label', desc: '选中项伸展开露出名字，其余只留图标', desc_en: 'The selected item stretches to show its name; the rest stay as icons', sku: 'nav_style:stretch_label' },
  { id: 'spotlight', label: '聚光追踪', label_en: 'Spotlight', desc: '深墨底栏，一束光追着选中项走', desc_en: 'A deep-ink bar with a beam of light following the selected item', sku: 'nav_style:spotlight' },
]

export function normalizeNavStyle(id) {
  return NAV_STYLES.some((s) => s.id === id) ? id : 'classic'
}
export function isPaidNavStyle(id) {
  return normalizeNavStyle(id) !== 'classic'
}
export function getNavStyle() {
  try { return normalizeNavStyle(localStorage.getItem(NAV_KEY)) } catch (e) { return 'classic' }
}

export const navStyleState = reactive({ id: getNavStyle() })

export function applyNavStyle(id) {
  const next = normalizeNavStyle(id)
  if (typeof document !== 'undefined') document.documentElement.setAttribute('data-nav-style', next)
  try { localStorage.setItem(NAV_KEY, next) } catch (e) { /* 忽略 */ }
  navStyleState.id = next
  return next
}

export function resolveOwnedNavStyle(id, ownedSkus) {
  const next = normalizeNavStyle(id)
  if (next === 'classic') return 'classic'
  const sku = NAV_STYLES.find((s) => s.id === next).sku
  return (ownedSkus || []).includes(sku) ? next : 'classic'
}
// 核当前样式：没拥有就换回经典，返回是否发生了回落
export function enforceOwnedNavStyle(ownedSkus) {
  const next = resolveOwnedNavStyle(navStyleState.id, ownedSkus)
  if (next === navStyleState.id) return false
  applyNavStyle(next)
  return true
}
export function initNavStyle() {
  return applyNavStyle(getNavStyle())
}
