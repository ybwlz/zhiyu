// 2026-12-31 网页阅读页/个人主页四走（390/1280 样本实走）：
// 阅读：游客每60秒发注定401的阅读上报、评论草稿串到下一篇、切篇旧状态残留、
// 作者卡取关无确认、AI总结中断文案带字面\n、上下章标签390折行。
// 主页：tab不进URL刷新丢、取关无确认、切用户旧列表残留、自己格子视图搜索无反应、
// 右栏加载失败装空、复习连续天数标成阅读。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
const reader = () => read('src/views/NoteReader.vue')
const profile = () => read('src/views/Profile.vue')

test('阅读上报：游客与无文档时不发注定 401/404 的请求', () => {
  const v = reader()
  const fn = v.slice(v.indexOf('const reportRead'), v.indexOf('let readTimer'))
  assert.ok(fn.includes('auth.isLogin'), '游客不发阅读时长上报')
  assert.ok(fn.includes('docId.value'), '文档没加载出来不发 /notes/null/read')
})

test('切篇：评论草稿先存回旧篇再清空，不串到下一篇', () => {
  const v = reader()
  const w = v.slice(v.indexOf('watch(() => route.params.key'), v.indexOf('// ── 全屏阅读器 UI'))
  assert.ok(w.includes('persistCommentDraft(oldKey)'), '切篇前按旧篇 key 落草稿')
  assert.ok(w.includes("commentText.value = ''"), '新篇评论框清空')
  assert.ok(w.includes('replyTarget.value = null'), '回复对象不串篇')
  assert.ok(w.includes('notFound.value = false'), '坏链接后切到好篇不残留不存在')
  assert.ok(w.includes('author.value = null'), '作者卡不残留上一篇作者')
  assert.ok(w.includes('seriesId.value = null'), '合集目录入口不残留')
  assert.ok(w.includes("summary.value = ''"), 'AI 总结不残留上一篇')
})

test('阅读页加载竞态：旧请求不盖新篇', () => {
  const v = reader()
  assert.ok(v.includes('let loadSeq'), 'load 有序号守卫')
  const load = v.slice(v.indexOf('const load = async'), v.indexOf('// 阅读时长上报'))
  assert.ok(load.includes('seq !== loadSeq'), '过期响应丢弃')
})

test('取关先确认点名：阅读页作者卡与主页头区同口径', () => {
  for (const [name, v] of [['reader', reader()], ['profile', profile()]]) {
    assert.ok(v.includes('confirmDialog'), name + ' 用现成确认框')
    assert.ok(v.includes("确定取消关注「{a}」吗？"), name + ' 取关确认点名')
  }
})

test('AI 总结中断文案不带字面反斜杠 n', () => {
  const v = reader()
  assert.ok(!v.includes("tr('\\\\n\\\\n"), '不能把 \\\\n\\\\n 当文案显示给用户')
})

test('上下章标签不折行', () => {
  const v = reader()
  assert.ok(/\.pn-src \{[^}]*white-space: nowrap/.test(v), '合集第几章标签整行不折')
})

test('主页 tab 进 URL：切换写 query、刷新/直达恢复、非法值回笔记', () => {
  const v = profile()
  assert.ok(v.includes('route.query.tab'), '从 URL 读 tab')
  const sw = v.slice(v.indexOf('const switchTab'), v.indexOf('const feedIcon'))
  assert.ok(sw.includes('router.push') && sw.includes('tab'), '切 tab 写进 URL（返回键能回上一个 tab）')
  assert.ok(v.includes('PROFILE_TABS'), 'tab 白名单校验')
})

test('主页切用户：旧列表/热力/成就/连续天数全清，旧请求不盖新用户', () => {
  const v = profile()
  const w = v.slice(v.indexOf('watch(() => route.params.key'))
  assert.ok(w.includes('lists.value ='), '切用户清旧 tab 列表')
  assert.ok(w.includes('heatRaw.value = []'), '清旧热力图')
  assert.ok(w.includes('achievements.value = []'), '清旧成就')
  assert.ok(w.includes('profile.value = null'), '清旧主页头')
  const lt = v.slice(v.indexOf('const loadTab'), v.indexOf('// ── 合集 tab'))
  assert.ok(lt.includes('uid.value !== forUid'), 'loadTab 竞态守卫')
})

test('自己主页格子视图搜索有反应：搜词时逐条列匹配，不对着文件夹格子装搜', () => {
  const v = profile()
  assert.ok(v.includes('!noteQuery.trim()'), '格子视图只在没搜词时显示')
  const f = v.slice(v.indexOf('const filteredNotes'), v.indexOf('const lists'))
  assert.ok(f.includes('toLowerCase'), '英文标题大小写不敏感')
})

test('他人主页右栏加载失败不装空；连续天数标复习且只在自己页', () => {
  const v = profile()
  assert.ok(v.includes('tabErrors.notes'), '右栏认笔记加载失败')
  assert.ok(!v.includes("$t('连续阅读')"), '复习 streak 不冒充连续阅读')
  assert.ok(v.includes("isMe && streak !== null"), '连续复习只在自己主页显示')
})
