// 2026-12-26 管理后台第八刀：自定义宠物审核 + 商城订单隔离 + 遗留
import fs from 'fs'
import assert from 'assert'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
let pass = 0
const t = (name, fn) => { try { fn(); pass++; console.log('ok -', name) } catch (e) { console.log('FAIL -', name, ':', e.message); process.exitCode = 1 } }
const ap = read('src/views/AdminPanel.vue')

t('自定义宠物审核模块：菜单 audit 权限+状态筛选+搜索传后端+分页删空回页', () => {
  assert(ap.includes("id: 'custompets'"), '无自定义宠物审核菜单')
  assert(/id: 'custompets'[^}]*perm: 'audit'/.test(ap), '权限点不是 audit（与后端不一致）')
  assert(/admin\/custom-pets'[^)]*q: cpQuery/.test(ap), '搜索未传后端')
  assert(ap.includes('cpStatus'), '无状态筛选')
  assert(/clampPage\(cpPage/.test(ap), '分页删空不回页')
  assert(ap.includes('没有符合条件的自定义宠物'), '搜索空态未明说')
})
t('宠物审核操作：通过定档六档/拒绝理由必填/下架上架/防连点/详情可看', () => {
  assert(ap.includes('cpPriceTiers') && ap.includes('600') && ap.includes('1500'), '无定档六档')
  assert(/approveCustomPet[\s\S]{0,600}final_price/.test(ap), '通过未传定档价')
  assert(ap.includes("openReject('pet', pet)") && ap.includes('驳回必须写理由'), '拒绝理由未必填')
  assert(ap.includes('/takedown') && ap.includes('/list'), '下架/上架未接')
  assert(/withOpsBusy\('cp'/.test(ap), '审核操作无防连点')
  assert(ap.includes('loadCustomPetDetail'), '详情不可看（性格/台词没法审）')
})
t('仪表盘待审宠物卡：数字与待审口径一致可点直达，无权限不点', () => {
  assert(ap.includes('custom_pet_pending'), '仪表盘无待审宠物数')
  assert(ap.includes("mod = 'custompets'"), '待审宠物卡不可点直达')
  assert(!ap.includes('stats.audit_pending ?? 0'), '快捷入口仍摆假 0')
})
t('商城订单隔离：商品/订单各自失败明说可重试，互不连带装空', () => {
  assert(ap.includes('goodsError') && ap.includes('ordersError'), '商品/订单无独立失败态')
  assert(!/async function loadMall\(\) \{\s*const r =/.test(ap), 'loadMall 仍串行连带')
  assert(ap.includes('商品加载失败') && ap.includes('订单加载失败'), '失败未分开明说')
  assert(/!goodsError && !filteredGoods\.length/.test(ap), '商品失败仍装空') // 第九刀商品加搜索后空态看 filteredGoods，失败守卫不变
  assert(/!ordersError && !orderList\.length/.test(ap), '订单失败仍装空')
})
t('商城上下架确认防连点且只刷商品不冲订单，订单详情可展开看', () => {
  assert(/toggleGoods[\s\S]{0,500}askConfirm/.test(ap), '上下架无确认')
  assert(/toggleGoods[\s\S]{0,700}loadGoods\(\)/.test(ap), '上下架后仍整页重拉连带订单')
  assert(ap.includes('ordExpand'), '订单详情不可展开')
})
console.log(pass + ' passed')
