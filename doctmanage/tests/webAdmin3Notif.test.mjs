// 2026-12-26 管理后台第三刀 + 网页通知偏好回归测试（静态断言，配合截图亲看）
import fs from 'fs'
import assert from 'assert'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
let pass = 0
const t = (name, fn) => { try { fn(); pass++; console.log('ok -', name) } catch (e) { console.log('FAIL -', name, ':', e.message); process.exitCode = 1 } }

const ap = read('src/views/AdminPanel.vue')
const st = read('src/views/Settings.vue')

t('各模块空态齐全（知屿币/兑换码/AI日志/管理员/仪表盘最新列表不再空白）', () => {
  for (const s of ['还没有知屿币流水', '还没有兑换码', '暂无 AI 使用记录', '暂无管理员', '暂无注册用户', '暂无笔记'])
    assert(ap.includes(s), '缺空态: ' + s)
})
t('审核/摘要空态不在加载中误报（loading 时不显暂无）', () => {
  assert(ap.includes("v-if=\"!loading && !loadErrorHere && !auditList.length\""), '审核空态无 loading/失败守卫')
  assert(ap.includes("v-if=\"!loading && !loadErrorHere && !digestList.length\""), '摘要空态无 loading/失败守卫')
})
t('危险/花钱操作有确认且防双击（发币/全站通知确认，按钮 busy 禁用）', () => {
  assert(ap.includes("title: t('发放知屿币')"), '发币无确认')
  assert(ap.includes("title: t('发送系统通知')"), '发通知无确认')
  for (const k of ['granting', 'genning', 'sendingNotice', 'savingBeian'])
    assert(ap.includes(k), '缺 busy 状态 ' + k)
})
t('选人后改搜索字不再发给旧人（清选择+已选明示）', () => {
  assert(ap.includes('onCoinQueryInput'), '搜索输入未清旧选择')
  assert(ap.includes("$t('已选：{name}（改搜索框会取消选择，避免发错人）', { name: coinSel.name })"), '未明示已选用户')
})
t('换页/搜索清勾选，全选不含站长（已选数不说谎）', () => {
  assert(ap.includes('selUsers.clear()') && ap.includes('selDocs.clear()'), 'load 未清勾选')
  assert(ap.includes('selectableUsers') && ap.includes("u.role !== 'admin' && u.id !== auth.user?.id"), '全选仍含站长/自己')
})
t('兑换码状态说人话（已过期不装待使用，有效期可见）', () => {
  assert(ap.includes('已过期') && ap.includes('codeStatus'), '兑换码无过期状态')
  assert(ap.includes('有效期'), '兑换码无有效期列')
})
t('历史通知发给人数说人话（不再显示 xN 原始串）', () => {
  assert(!ap.includes('{{ h.target_id }}'), '仍显示 target_id 原始串')
  assert(ap.includes('sent_count'), '未用 sent_count')
})
t('用户表积分改知屿币口径', () => {
  assert(!ap.includes('>积分<'), '仍叫积分')
  assert(ap.includes('知屿币'), '无知屿币')
})
t('设置页有通知偏好整页（入口+分类开关+真接口+失败回滚明说）', () => {
  assert(st.includes("section === 'notifications'"), '无通知设置页')
  assert(st.includes("title: '通知'"), '设置主页无通知入口')
  assert(st.includes('/notifications/prefs'), '未接偏好接口')
  for (const s of ['点赞', '收藏', '评论与回复', '私信', '好友动态', '更新动态', '每日摘要'])
    assert(st.includes(s), '缺分类 ' + s)
  assert(st.includes('系统通知'), '未说明系统通知口径')
})
console.log(pass + ' passed')
