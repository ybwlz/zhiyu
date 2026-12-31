// 2026-12-31 网页管理员第六刀复走回归（真后端样本 18 模块 + 批量/筛选/详情返回/日志/英文）：
// ①批量部分失败只报个数：失败项不在本页时勾选看不见、重试永远失败、无逐项原因。
// ②评论里点公开笔记离开后台，后退筛选/页码/滚动全丢。
// ③操作日志筛选只有 7 个动作（共 25 个），删用户/作废码/改价等筛不出来。
// ④英文：通知默认标题「系统通知」漏中文、商城商品名/说明不译、服务端中文错误不译。
// ⑤删评论确认不说是哪条谁的、取消管理员不说后果；批量确认不列对象（跨页勾选看不见）。
// ⑥筛选只能逐个清（✕ 只清搜索词，分段筛选留着）；空态无去处（管理员/摘要/AI日志/合集/商品）。
import fs from 'fs'
import assert from 'assert'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
let pass = 0
const t = (name, fn) => { try { fn(); pass++; console.log('ok -', name) } catch (e) { console.log('FAIL -', name, ':', e.message); process.exitCode = 1 } }
const ap = read('src/views/AdminPanel.vue')
const en = read('src/i18n/en-admin-panel.js')

t('批量失败逐项报名字与原因，已不存在的不再留勾选死重试', () => {
  assert(ap.includes('batchItemLabel'), '应有批量条目名字助手')
  assert(ap.includes('gone'), '404 已不存在应单独计数并移出勾选')
  assert(/failed\.push\(\{ item: it, reason/.test(ap), '失败应带逐项原因')
  assert(ap.includes('失败明细：{detail}'), 'toast 应带失败明细')
})

t('批量确认列出对象名字（跨页勾选也看得见要动谁）', () => {
  assert(ap.includes('batchNames'), '应有批量对象名单助手')
  for (const fn of ['batchBanUsers', 'batchDelUsers', 'batchDelDocs', 'batchDelComments'])
    assert(new RegExp(fn + '[\\s\\S]{0,600}batchNames').test(ap), fn + ' 确认应列名字')
})

t('评论所属笔记页内预览，不离开后台丢筛选', () => {
  assert(!ap.includes(`<router-link v-else-if="c.doc_visibility === 'public'"`), '公开笔记不许跳出后台')
  assert(ap.includes('打开阅读页'), '预览里应给打开阅读页的去处')
})

t('操作日志全部动作可筛', () => {
  for (const a of ['delete_user', 'unban_user', 'unpublish_doc', 'audit_approve', 'audit_reject', 'gen_codes', 'revoke_code', 'site_config', 'hide_series', 'unhide_series', 'mall_goods_active', 'mall_goods_off', 'mall_goods_price', 'delete_crash_report', 'feedback_update', 'custom_pet_approve', 'custom_pet_reject', 'custom_pet_takedown', 'custom_pet_list'])
    assert(new RegExp(`value: '${a}'`).test(ap), a + ' 应在日志筛选里')
})

t('日志详情固定文案翻译（反馈状态/备案/面值）', () => {
  assert(ap.includes('状态改为'), '应处理反馈状态详情')
  assert(ap.includes('备案配置更新'), '应处理备案详情')
  assert(/面值/.test(ap), '应处理兑换码面值详情')
})

t('英文不漏：通知默认标题/商品名说明/服务端错误', () => {
  assert(!ap.includes(`|| '系统通知'`), '默认标题须走 t()')
  assert(ap.includes('$t(g.name)'), '商品名应翻译')
  assert(ap.includes('$t(g.desc)'), '商品说明应翻译')
  assert(ap.includes('humanError'), 'errText 应走 humanError 翻服务端中文')
})

t('危险确认说清对象与后果', () => {
  assert(/确认删除\{name\}的这条评论/.test(ap), '删评论确认应点名作者与内容')
  assert(ap.includes('立即失去后台权限'), '取消管理员应说后果')
})

t('一键清除筛选（搜索词+分段一起清）', () => {
  assert(ap.includes('clearFilters'), '应有清除筛选助手')
  assert((ap.match(/清除筛选/g) || []).length >= 6, '各筛选模块应有清除筛选入口')
})

t('空态有去处', () => {
  assert(ap.includes('去用户管理设置'), '管理员空态应给去处按钮')
  assert(ap.includes('用户用 AI 时的记录会到这里'), 'AI 日志空态应说来源')
  assert(ap.includes('用户在应用里建的合集会到这里'), '合集空态应说来源')
})

t('新文案有英文翻译', () => {
  for (const k of ['清除筛选', '打开阅读页', '去用户管理设置', '失败明细：{detail}'])
    assert(en.includes(`'${k}':`) || en.includes(`"${k}":`), k + ' 应有英文翻译')
})

console.log(pass + ' passed')
t('390 标签不裁字（inline-flex 撑行高）', () => {
  assert(ap.includes('.role-tag, .audit-tag { display: inline-flex'), '标签应 inline-flex')
})
