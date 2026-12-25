// 2026-12-26 管理后台第四刀 + 网页剩余页走查（通知/收藏/关注粉丝/合集详情/他人主页/搜索）回归测试
import fs from 'fs'
import assert from 'assert'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
let pass = 0
const t = (name, fn) => { try { fn(); pass++; console.log('ok -', name) } catch (e) { console.log('FAIL -', name, ':', e.message); process.exitCode = 1 } }

const ap = read('src/views/AdminPanel.vue')
const fav = read('src/views/MeFavorites.vue')
const fol = read('src/views/Follows.vue')
const ser = read('src/views/Series.vue')
const pro = read('src/views/Profile.vue')
const sq = read('src/views/NotesSquare.vue')
const mh = read('src/shells/mobile/MobileHeader.vue')
const nb = read('src/components/NavBar.vue')
const shell = read('src/shells/app/AppShell.vue')

t('后台 AI 日志「页面」说人话（editor/note-reader 等原始值不直显）', () => {
  assert(ap.includes('aiPageLabel'), '无 aiPageLabel 映射')
  for (const s of ['编辑器', '笔记阅读', '笔记广场']) assert(ap.includes(s), '缺页面名 ' + s)
  assert(!ap.includes("{{ l.page || '—' }}"), '仍直显原始 page')
})
t('后台通知指定用户明说可多选', () => {
  assert(ap.includes('指定用户（可多选）'), '选项未明说可多选')
  assert(ap.includes('选择通知用户（可多选）'), '选人弹窗未明说可多选')
})
t('后台仪表盘 moderator 无 users/notes 权限不误报加载失败、最新列表明说无权限、快捷入口按权限显', () => {
  assert(ap.includes('canSee'), '无 canSee 权限判断')
  assert(ap.includes('你没有用户管理权限'), '最新注册无权限说明')
  assert(ap.includes('你没有笔记管理权限'), '最新笔记无权限说明')
  assert(/canSee\('users'\)/.test(ap) && /canSee\('docs'\)/.test(ap), '仪表盘未按权限加载/显示')
})
t('后台搜索框有清除按钮（用户/笔记/评论/选人），清了立刻重查', () => {
  assert((ap.match(/ap-search-clear/g) || []).length >= 4, '清除按钮不足 4 处')
  assert(ap.includes('clearSearch'), '无 clearSearch')
})
t('通知文案三端共用一份且覆盖全部类型（回复/合集新章/订阅更新/引用，不露原始 JSON）', () => {
  const util = read('src/utils/notiText.js')
  for (const s of ['回复了你的评论', '追更的合集', '更新了你订阅的笔记', '引用了你的笔记'])
    assert(util.includes(s), '缺通知文案 ' + s)
  assert(!util.includes('return n.extra'), '仍回原始 extra')
  for (const [name, src] of [['MobileHeader', mh], ['NavBar', nb], ['AppShell', shell]])
    assert(src.includes('notiText'), name + ' 未用共用 notiText')
  assert(!mh.includes('actor_nickname'), '手机端仍读不存在的 actor_nickname（永远显示有人）')
})
t('桌面侧栏有通知入口（未读数+面板），不再只有手机能看通知', () => {
  assert(shell.includes('消息通知'), '侧栏无通知入口')
  assert(shell.includes('/notifications'), '侧栏未接通知接口')
})
t('通知加载失败明说可重试，全部已读/删除失败不假装成功', () => {
  assert(mh.includes('notiError'), '手机通知面板无失败态')
  assert(nb.includes('notiError'), '桌面通知面板无失败态')
  assert(!/catch \(e\) \{ \/\* 忽略 \*\/ \}\n\s*unread\.value = 0/.test(nb), '全部已读失败仍清未读')
})
t('收藏页加载失败明说可重试、游客给登录去处（不冒充还没有收藏）', () => {
  assert(fav.includes('loadError'), '收藏无失败态')
  assert(fav.includes('重新加载'), '收藏失败无重试')
  assert(fav.includes('登录后查看收藏'), '游客无登录引导')
})
t('关注粉丝：搜不到与真空分开、加载失败可重试、关注按钮防连点、游客关注去登录', () => {
  assert(fol.includes('没有找到'), '搜不到仍报还没有关注')
  assert(fol.includes('loadError'), '关注列表无失败态')
  assert(fol.includes('followBusy'), '关注按钮无防连点')
  assert(/redirect/.test(fol), '游客关注未带回跳登录')
})
t('合集详情：游客加入/追更去登录带回跳、加载失败留页可重试、未公开章节不可点（非作者）', () => {
  assert(ser.includes('detailError'), '合集详情无失败态')
  assert(/redirect/.test(ser), '游客操作未带回跳登录')
  assert(ser.includes(':disabled'), '未公开章节仍可点')
})
t('他人主页：加载失败与用户不存在分开可重试、游客关注/消息去登录带回跳', () => {
  assert(pro.includes('loadFailed'), '主页无独立失败态')
  assert(pro.includes('重新加载'), '主页失败无重试')
  assert(/redirect/.test(pro), '游客关注/消息未带回跳')
})
t('搜索：取消不改已生效搜索词、笔记搜索失败明说可重试（不冒充没找到）', () => {
  assert(sq.includes('searchDraft'), '搜索框仍直接绑生效词（取消也生效）')
  assert(sq.includes('feedError'), '笔记搜索无失败态')
})
t('侧栏「我」只在自己主页高亮，看他人主页不高亮', () => {
  assert(!shell.includes("p.startsWith('/zhiyu/user/') && p !== '/zhiyu/user/favorites'"), '他人主页仍高亮我')
})
console.log(pass + ' passed')
