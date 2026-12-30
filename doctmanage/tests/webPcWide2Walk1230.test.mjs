// 网页 PC 桌面宽屏二走（2026-12-30）：1280/1440/1920 逐页走主页/广场/书房/
// 消息/阅读/编辑/设置/商城/学习/AI/管理员，无横滚、内容列限宽、宠物不压按钮、
// 下拉锚定不冲屏、玄黑可读。成立的问题：
// ① 商城兑换码输入框被挤成 30px 小方块、兑换钮拉满 420px——.redeem-btn 的
//    width:auto 写在 .exchange-btn{width:100%} 之前，同权重后者赢；
//    pin-submit/modal-buy 因定义在后没事，唯独兑换钮中招（各宽度都坏，宽屏最显眼）；
// ② 兑换卡整列拉满（960）与上方余额卡 520 不对齐，宽屏下空一大截。
import fs from 'fs'
import assert from 'assert'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
let pass = 0
const t = (name, fn) => { try { fn(); pass++; console.log('ok -', name) } catch (e) { console.log('FAIL -', name, ':', e.message); process.exitCode = 1 } }
const mall = read('src/views/Mall.vue')

t('兑换钮宽度不被 exchange-btn 的 width:100% 盖掉', () => {
  assert.match(mall, /\.redeem-row \.redeem-btn \{[^}]*width: auto;/)
})
t('兑换卡限宽与余额卡对齐不拉满整列', () => {
  assert.match(mall, /\.redeem-card \{[^}]*max-width: 520px;/)
})
t('兑换输入框可伸缩且触控≥40', () => {
  assert.match(mall, /\.redeem-input \{[^}]*flex: 1;[^}]*min-height: 40px;/)
})
console.log(pass + ' passed')
