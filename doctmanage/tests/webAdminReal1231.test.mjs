// 2026-12-31 网页管理员真后端走查回归（真库+样本 18 模块逐个走、390+1280 截图）：
// ①用户行「更多」菜单点「设管理员/删除用户」直接报错（closeMore 先把
//   moreMenu 置 null，再读 moreMenu.user 必抛），两个功能全死。
// ②知屿币选人框 blur 用模板里的 setTimeout（Vue 模板不暴露），每次失焦
//   抛错、下拉永远不关。
// ③商城管理只有上下架、没有改价（后端接口也不存在）。
// ④操作日志里删崩溃报告/处理反馈显「其他操作/其他对象」。
// ⑤390 商城商品名被 flex 挤成竖排（商品/类型/说明三个匿名 flex 项互挤）。
import fs from 'fs'
import assert from 'assert'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
let pass = 0
const t = (name, fn) => { try { fn(); pass++; console.log('ok -', name) } catch (e) { console.log('FAIL -', name, ':', e.message); process.exitCode = 1 } }
const ap = read('src/views/AdminPanel.vue')
const en = read('src/i18n/en-admin-panel.js')

t('更多菜单先取用户再关菜单（设管理员/删除用户不死）', () => {
  assert(!ap.includes('closeMore(); openManager(moreMenu.user)'), '不许关菜单后再读 moreMenu.user')
  assert(!ap.includes('closeMore(); delUser(moreMenu.user)'), '不许关菜单后再读 moreMenu.user')
  assert(ap.includes('function morePick'), '应有先捕获用户再关菜单的助手')
  assert(ap.includes('morePick(openManager)'), '设管理员走 morePick')
  assert(ap.includes('morePick(delUser)'), '删除用户走 morePick')
})

t('选人框 blur 不在模板里用 setTimeout', () => {
  assert(!ap.includes('@blur="setTimeout'), '模板 setTimeout 不存在、必抛错')
  assert(ap.includes('closeCoinSelSoon'), '应有脚本内延时关闭助手')
})

t('商城商品可改价（入口+确认+调接口）', () => {
  assert(ap.includes('/price'), '应调用改价接口')
  assert(ap.includes('改价'), '应有改价入口文案')
  assert(ap.includes('saveGoodsPrice'), '应有保存改价逻辑')
})

t('操作日志动作/对象说人话（崩溃/反馈/改价）', () => {
  assert(ap.includes("delete_crash_report: '删除崩溃报告'"), '删崩溃报告动作名')
  assert(ap.includes("feedback_update: '处理反馈'"), '处理反馈动作名')
  assert(ap.includes("mall_goods_price: '商品改价'"), '商品改价动作名')
  assert(ap.includes("crash_report: '崩溃报告'"), '崩溃报告对象名')
  assert(ap.includes("feedback: '反馈'"), '反馈对象名')
})

t('390 商品名不被挤成竖排（内容包一层）', () => {
  assert(ap.includes('class="goods-cell"'), '商品单元格内容应包一层 span')
})

t('新文案有英文翻译', () => {
  for (const k of ['改价', '删除崩溃报告', '处理反馈', '商品改价', '崩溃报告', '反馈'])
    assert(en.includes(`'${k}':`), k + ' 应有英文翻译')
})

console.log(pass + ' passed')
