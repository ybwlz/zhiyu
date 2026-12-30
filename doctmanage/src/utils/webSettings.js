// 网页版设置做厚（2026-12-26）：搜索索引（含子项词）、阅读排版、语言偏好。
// 阅读排版与阅读页排版面板是同一份本地数据（zhiyu_reader_typeset），
// 设置页改完打开任意笔记立刻按新排版显示；归一化口径与 NoteReader 一致。

import { setLanguage } from '../i18n/index.js'

export const READER_TYPESET_KEY = 'zhiyu_reader_typeset'
export const LANGUAGE_KEY = 'zhiyu_language'

export function clampFontSize(fs) {
  const n = Number(fs)
  if (!Number.isFinite(n)) return 15.5
  return Math.min(19, Math.max(13.5, n))
}

export function normalizeTypeset(saved) {
  const s = saved && typeof saved === 'object' ? saved : {}
  return {
    fs: typeof s.fs === 'number' ? clampFontSize(s.fs) : 15.5,
    lh: [1.8, 2, 2.3].includes(s.lh) ? s.lh : 2,
    font: s.font === 'serif' ? 'serif' : 'sans',
    bg: ['paper', 'cream', 'dark'].includes(s.bg) ? s.bg : 'paper',
    brightness: typeof s.brightness === 'number'
      ? Math.min(100, Math.max(60, s.brightness)) : 100,
  }
}

export function loadTypeset() {
  try { return normalizeTypeset(JSON.parse(localStorage.getItem(READER_TYPESET_KEY) || 'null')) }
  catch (e) { return normalizeTypeset(null) }
}

export function saveTypeset(t) {
  const v = normalizeTypeset(t)
  try { localStorage.setItem(READER_TYPESET_KEY, JSON.stringify(v)) } catch (e) { /* 忽略 */ }
  return v
}

// 语言：英文界面已上线（第一批覆盖外壳与高频页），切换即时生效，
// 偏好存 localStorage（zhiyu_language）；实际切换统一走 i18n 的 setLanguage，
// 这里只保留选项与兼容入口，不另存一套状态。
export const LANGUAGE_OPTIONS = [
  { id: 'system', label: '跟随系统', sub: '按浏览器语言' },
  { id: 'zh', label: '中文', sub: '简体中文' },
  { id: 'en', label: 'English', sub: '英文界面' },
]

export function normalizeLanguage(v) {
  return LANGUAGE_OPTIONS.some(o => o.id === v) ? v : 'system'
}

export function loadLanguage() {
  try { return normalizeLanguage(localStorage.getItem(LANGUAGE_KEY)) }
  catch (e) { return 'system' }
}

export function applyLanguage(v) {
  return setLanguage(normalizeLanguage(v))
}

// 搜索设置索引：子项也要能搜到并直达子页（字体/密码/邮箱/通知/语言…）。
// keywords 是别名，title/sub 是展示文案。
export const SETTINGS_SEARCH_INDEX = [
  { title: '主题', sub: '墨白、玄黑、蓝天、暖纸，商城主题，壁纸', section: 'appearance', keywords: '外观 颜色 深色 夜间 黑底 白底 商城主题 墨绿 晚霞 深海 壁纸 背景 纯净 theme appearance color dark night ink white deep black blue sky warm paper shop wallpaper background plain' },
  { title: '阅读排版', sub: '字号、行距、字体、阅读背景、亮度', section: 'appearance', keywords: '字体 字号 行距 衬线 背景 亮度 阅读 font size line spacing serif background brightness reading layout' },
  { title: '个人资料', sub: '头像、昵称、简介、兴趣', section: 'account-profile', keywords: '资料 头像 昵称 名字 简介 兴趣 账号 profile avatar nickname name bio interests account' },
  { title: '邮箱', sub: '绑定或更换邮箱', section: 'account-email', keywords: '邮箱 绑定 验证码 账号 email link verification code account' },
  { title: '密码', sub: '修改或设置登录密码', section: 'account-password', keywords: '密码 改密 登录 账号 安全 password change sign-in login account security' },
  { title: '修改 ID', sub: '每月可改一次', section: 'account-id', keywords: 'ID 用户名 账号 id username account change' },
  { title: '注销账号', sub: '注销后不能再登录', section: 'account-cancel', keywords: '注销 删除账号 危险 delete account cancel danger' },
  { title: '隐私', sub: '主页、点赞收藏、被搜索、在线状态', section: 'privacy', keywords: '隐私 公开 可见 搜索到 在线 已读 privacy public visible search online read receipts' },
  { title: '通知', sub: '点赞、评论、私信等提醒开关', section: 'notifications', keywords: '通知 消息 提醒 点赞 评论 收藏 摘要 notifications messages alerts likes comments favorites digest' },
  { title: '私信权限', sub: '谁能给我发私信、已读回执', section: 'privacy', keywords: '私信 已读回执 隐私 messages read receipts privacy permission' },
  { title: '语言', sub: '中文、English、跟随系统', section: 'language', keywords: '语言 中文 英文 English 系统 language chinese english system' },
  { title: '开机自启动', sub: '桌面版才有', section: 'general', keywords: '开机 自启动 桌面 通用 startup launch desktop general autostart' },
  { title: '宠物', sub: '喂食、性格、喂养记录、伙伴', path: '/zhiyu/pet', keywords: '宠物 喂食 性格 伙伴 小卷 阿玄 pet feeding personality companions xiao juan a xuan' },
  { title: 'AI 记忆', sub: 'AI 自动记的偏好，查看修改删除', path: '/zhiyu/ai-memory', keywords: 'AI 记忆 偏好 记住 ai memory preferences remember' },
  { title: 'MCP管理', sub: '接入、权限、调用记录', path: '/zhiyu/mcp', keywords: 'MCP 接入 权限 外部 mcp access permissions external' },
  { title: '任务中心', sub: '导入、导出、AI 任务', path: '/zhiyu/tasks', keywords: '任务 导入 导出 下载 tasks import export download task center' },
  { title: '草稿箱', sub: '没写完的和修改稿', path: '/zhiyu/drafts', keywords: '草稿 drafts draft' },
  { title: '回收站', sub: '删掉的笔记保留 30 天', path: '/zhiyu/recycle-bin', keywords: '回收站 删除 恢复 recycle bin delete restore trash' },
  { title: '关于', sub: '版本、官网、隐私政策、用户协议', section: 'about', keywords: '关于 版本 更新 官网 协议 政策 about version update website terms policy' },
]

export function searchSettings(q) {
  const k = String(q || '').trim().toLowerCase()
  if (!k) return []
  return SETTINGS_SEARCH_INDEX.filter(e =>
    (e.title + ' ' + e.sub + ' ' + e.keywords).toLowerCase().includes(k))
}
