// 2026-12-28 官网 Windows 旧版明说 + 网页管理员走查遗留
// 核真：version.json windows build 12（文件 2026-12-02 更新），手机已 build 86；
// 下载页/首页却给 Windows 卡顶手机版 v 号、写「应用内自动更新」、Windows 设备还标推荐——装新。
// 管理员：商城商品/订单加载失败直显英文 error 码（mallErrMsg 绕过 errText）、
// 订单翻页失败页码不回滚、兑换码有效期天数无上限（超大数后端溢出 500）。
import fs from 'fs'
import assert from 'assert'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
let pass = 0
const t = (name, fn) => { try { fn(); pass++; console.log('ok -', name) } catch (e) { console.log('FAIL -', name, ':', e.message); process.exitCode = 1 } }
const dl = read('src/views/Download.vue')
const home = read('src/views/Home.vue')
const downloads = read('src/utils/downloads.js')
const ap = read('src/views/AdminPanel.vue')

t('downloads.js 有旧版判定与文件更新日期（HEAD last-modified），不写死日期', () => {
  assert(downloads.includes('export function winStale'), '无 winStale')
  assert(downloads.includes('last-modified'), '未读 last-modified')
  assert(!/2026-12-02/.test(downloads + dl + home), '日期写死，换新包就成假话')
})

t('下载页 Windows 卡明说旧版：不顶手机版 v 号、不吹自动更新、标旧版', () => {
  const card = dl.slice(dl.indexOf('<h2>Windows</h2>'), dl.indexOf('<h2>Android</h2>'))
  assert(!card.includes('v{{ version }}'), 'Windows 卡仍显手机版 v 号')
  assert(card.includes('旧版'), 'Windows 卡未明说旧版')
  assert(card.includes('winUpdated') || card.includes('更新于'), '未显文件更新日期')
  assert(!dl.includes('应用内自动更新'), '仍吹应用内自动更新')
  assert(!dl.includes('新版会自动提示更新'), '安装步骤仍说自动提示更新')
  assert(dl.includes('网页版'), '未引导先用网页版')
})

t('Windows 设备不再把旧包标推荐（推荐改网页版），安卓推荐不回归', () => {
  assert(!/Windows\/i\.test\(ua\)\) return 'windows'/.test(dl), '下载页仍推荐 Windows 旧包')
  assert(!/Windows\/i\.test\(ua\)\) return 'windows'/.test(home), '首页仍推荐 Windows 旧包')
  assert(/Android\/i\.test\(ua\)\) return 'android'/.test(dl), '安卓推荐回归')
})

t('首页 Windows 卡不顶手机版 v 号、明说旧版 build', () => {
  const card = home.slice(home.indexOf('<h3>Windows</h3>'), home.indexOf('<h3>Android</h3>'))
  assert(!card.includes('v{{ dlVersion }}'), '首页 Windows 仍显手机版 v 号')
  assert(card.includes('旧版'), '首页未明说旧版')
  assert(card.includes('winBuild'), '首页未显 Windows build')
})

t('iOS 口径不回归：敬请期待仍在', () => {
  assert(dl.includes('敬请期待') && dl.includes('尚未上架'), 'iOS 口径被改坏')
})

t('管理员商城加载失败走 errText 人话，不直显英文 error 码', () => {
  assert(!ap.includes('mallErrMsg'), '仍有 mallErrMsg 直显 error')
  assert(/goodsError\.value = errText\(e/.test(ap), '商品失败未走 errText')
  assert(/ordersError\.value = errText\(e/.test(ap), '订单失败未走 errText')
})

t('管理员订单翻页失败页码回滚（与其它模块同口径）', () => {
  const seg = ap.slice(ap.indexOf('async function loadOrders'), ap.indexOf('async function loadMall'))
  assert(seg.includes('prevPage'), 'loadOrders 无页码回滚')
})

t('兑换码有效期天数前端封顶 3650 并明说', () => {
  assert(/codeDays\.value > 3650/.test(ap), '前端未封顶天数')
  assert(ap.includes('max="3650"'), '输入框无 max')
})

console.log(`\n${pass} passed`)
