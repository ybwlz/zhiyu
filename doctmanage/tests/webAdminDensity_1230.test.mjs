// 2026-12-30 网页管理员密度刀（18 模块 390+1280+玄黑截图走查）：
// yao 12-30 定收密度——大按钮大列表大文字/页面套页面/滑动区太小收紧，
// 表格行高收紧但触控≥40，文案人话不漏英文枚举，页底不堆入口，
// 弹窗只小确认、填东西页内面板，批量栏勾选才出现、翻页回顶不动。
// 改前实测：仪表盘统计卡图标+26px 数字+标签竖排一卡约 110 高，390 两列
// 九卡占五排整屏；表格行 9px 上下内距约 46 高；筛选段/小按钮触控只有
// 28 上下；表单卡/趋势卡/审核卡内距 16、空态 30、文本域 140 高。
import fs from 'fs'
import assert from 'assert'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
let pass = 0
const t = (name, fn) => { try { fn(); pass++; console.log('ok -', name) } catch (e) { console.log('FAIL -', name, ':', e.message); process.exitCode = 1 } }
const ap = read('src/views/AdminPanel.vue')
const css = ap.split('<style scoped>')[1]
const rule = (sel) => {
  const i = css.indexOf('\n' + sel + ' {')
  assert(i >= 0, '缺规则 ' + sel)
  return css.slice(i, css.indexOf('}', i))
}
const mobile = css.split('@media (max-width: 900px)')[1]

t('页框与标题收紧', () => {
  assert(rule('.admin-panel').includes('padding: 16px 20px 28px'), '页框内距应收紧')
  assert(rule('.ap-head-title').includes('font-size: 18px'), '模块标题 20→18')
  assert(rule('.ap-head').includes('margin-bottom: 10px'), '标题区下距收紧')
  assert(rule('.ap-nav-item').includes('padding: 7px 10px'), '侧栏行收紧')
})

t('仪表盘统计卡不再竖排占屏', () => {
  assert(rule('.stat-card').includes('padding: 10px 8px 8px'), '统计卡内距收紧')
  assert(rule('.stat-card b').includes('font-size: 22px'), '统计数字 26→22')
  assert(mobile.includes('grid-template-columns: repeat(3, minmax(0, 1fr))'),
    '390 统计卡应三列（九卡三排，不占五排整屏）')
  assert(!mobile.includes('.stat-card:last-child { grid-column: span 2; }'),
    '三列后末卡不许再跨两列撑宽')
  assert(rule('.quick-item').includes('min-height: 40px'), '快捷入口触控≥40')
  assert(rule('.echart-box.tall').includes('height: 230px'), '趋势图高收紧')
})

t('表格行高收紧、操作触控不缩水', () => {
  assert(rule('.ap-table th').includes('padding: 6px 10px'), '表头行高收紧')
  assert(rule('.ap-table td').includes('padding: 6px 10px'), '表格行高收紧')
  assert(mobile.includes('.ap-table tr {') && mobile.includes('padding: 8px 12px'),
    '390 卡片行内距收紧')
  assert(mobile.includes('.ops .ap-btn.sm') && mobile.includes('min-height: 40px'),
    '390 操作按钮触控≥40')
})

t('筛选段/输入/按钮触控≥40 且不臃肿', () => {
  assert(rule('.filter-seg button').includes('min-height: 40px'), '筛选段触控≥40')
  assert(rule('.ap-input').includes('min-height: 40px'), '输入框触控≥40')
  assert(rule('.ap-btn').includes('min-height: 40px'), '主按钮触控≥40')
  assert(rule('.ap-back').includes('min-height: 40px'), '返回应用触控≥40')
  assert(rule('.more-menu button').includes('min-height: 40px'), '更多菜单触控≥40')
})

t('表单卡/列表卡/空态收紧，滑动区不被压', () => {
  assert(rule('.form-card').includes('padding: 12px'), '表单卡内距 16→12')
  assert(rule('.form-card').includes('margin-bottom: 12px'), '表单卡下距收紧')
  assert(rule('.trend-card, .audit-card').includes('padding: 12px'), '趋势/审核卡内距收紧')
  assert(rule('.empty-tip').includes('padding: 18px'), '空态 30→18')
  assert(rule('.ap-input.ta').includes('min-height: 100px'), '文本域 140→100')
  assert(rule('.digest-card').includes('padding: 10px 12px'), '摘要卡收紧')
  assert(rule('.batch-bar').includes('padding: 8px 10px'), '批量栏收紧')
})

t('既有行为不动：批量栏勾选才出现、翻页回顶、枚举说人话', () => {
  assert(ap.includes('scrollTopIfPageChanged'), '翻页回顶保留')
  for (const sel of ['selUsers', 'selDocs', 'selAudits', 'selComments'])
    assert(ap.includes(`v-if="${sel}.count.value"`), sel + ' 批量栏仍勾选才出现')
  for (const fn of ['roleLabel', 'auditLabel', 'fbStatusLabel', 'goodsTypeLabel', 'logActionLabel'])
    assert(ap.includes(fn), fn + ' 人话标签保留')
  assert(!/\{\{ [a-z]+\.(status|type|action|visibility|audit_status) \}\}/.test(ap),
    '模板不许直出英文枚举')
})

console.log(pass + ' passed')
