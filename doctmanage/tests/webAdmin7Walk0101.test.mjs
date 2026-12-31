// 2027-01-01 网页管理员第七刀走查回归（18 模块逐个走真实操作）：
// ①链接可见（unlisted）笔记在笔记管理里谎报「私密」、筛不出来、
//   没有下架按钮（批量下架也跳过），评论所属笔记标「私密笔记」，
//   预览里也没有打开阅读页——链接能打开的违规笔记在后台无从处置。
// ②仪表盘「待处理反馈/待审自定义宠物」卡点进去不带筛选：上次在
//   反馈页留了「已处理」、宠物页留了「已上架」，点卡还是旧筛选，
//   待处理数对不上列表。
// ③知屿币流水里宠物解锁（pet_unlock:*）显泛称「知屿币变动」，
//   类型筛选里也没有这一类，查不到谁花币解锁了宠物。
// ④操作日志详情只有 title 悬停，390 窄屏点不开看不全。
// ⑤用户行「发币」跳知屿币页时上一个人的备注/数量残留，
//   备注会通知到新选的人头上。
import fs from 'fs'
import assert from 'assert'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
let pass = 0
const t = (name, fn) => { try { fn(); pass++; console.log('ok -', name) } catch (e) { console.log('FAIL -', name, ':', e.message); process.exitCode = 1 } }
const ap = read('src/views/AdminPanel.vue')
const en = read('src/i18n/en-admin-panel.js')

t('链接可见笔记可筛、说人话、可下架', () => {
  assert(ap.includes("dVis = 'unlisted'"), '可见性筛选应有链接可见')
  assert(ap.includes('链接可见'), '行里应显链接可见而不是私密')
  assert(!ap.includes("d.visibility === 'public' ? $t('公开') : $t('私密')"),
    '可见性不许二分谎报')
  assert(/batchUnpublishDocs[\s\S]{0,200}visibility !== 'private'/.test(ap),
    '批量下架应含链接可见')
  assert(/v-if="d\.visibility !== 'private'"[^>]*unpublishDoc/.test(ap),
    '下架按钮应对链接可见也出现')
})

t('评论所属笔记与预览认链接可见', () => {
  assert(!ap.includes(`c.doc_visibility !== 'public'`),
    '链接可见不许标私密笔记')
  assert(/previewDocData\.visibility !== 'private'/.test(ap),
    '预览打开阅读页应对链接可见出现')
})

t('仪表盘待处理卡直达对应筛选', () => {
  assert(ap.includes('jumpToFeedback'), '反馈卡应带待处理筛选直达')
  assert(/jumpToFeedback[\s\S]{0,200}fbStatus\.value = 'new'/.test(ap),
    '反馈卡应预置待处理')
  assert(ap.includes('jumpToCustomPets'), '宠物卡应带待审筛选直达')
  assert(/jumpToCustomPets[\s\S]{0,200}cpStatus\.value = 'pending_review'/.test(ap),
    '宠物卡应预置待审')
})

t('币流水类型筛选含宠物解锁', () => {
  assert(ap.includes("value: 'pet_unlock'"), '类型筛选应有宠物解锁')
  assert(ap.includes('解锁宠物'), '应有解锁宠物人话标签')
})

t('操作日志详情窄屏可点开看全', () => {
  assert(ap.includes('logExpand'), '日志详情应可展开')
  assert(/logExpand === l\.id/.test(ap), '展开态应切换全文')
})

t('用户行发币不带上一个人的备注数量', () => {
  assert(/function openCoinFor[\s\S]{0,300}coinNote\.value = ''/.test(ap),
    'openCoinFor 应清备注')
  assert(/function openCoinFor[\s\S]{0,300}coinAmount\.value = 100/.test(ap),
    'openCoinFor 应重置数量')
})

t('英文词典有新文案', () => {
  for (const k of ['链接可见', '解锁宠物'])
    assert(en.includes(`'${k}'`), k + ' 应有英文')
})

console.log(pass + ' passed')
