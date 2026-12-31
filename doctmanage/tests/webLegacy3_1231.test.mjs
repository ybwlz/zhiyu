// 2026-12-31 网页遗留三件（台账 build90 遗留清单复核）
// 核真：广场合集栏/搜索合集/合集页广场 tab/作者主页合集 tab 此前已补
// 加载更多，专注热力图月份刻度 12-30 已补；仍剩的真缺口：
// ①AI 出题挑公开合集只拉第一页 20 本、无总数无加载更多，合集多时
//   第 21 本起永远挑不到；②热力图图例只有「少/多」，看不出每档是
//   多少分钟。另守卫已补的翻页/刻度不回退。
import fs from 'fs'
import assert from 'assert'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
let pass = 0
const t = (name, fn) => { try { fn(); pass++; console.log('ok -', name) } catch (e) { console.log('FAIL -', name, ':', e.message); process.exitCode = 1 } }
const q = read('src/views/Questions.vue')
const focus = read('src/views/Focus.vue')
const series = read('src/views/Series.vue')
const square = read('src/views/NotesSquare.vue')

t('出题公开合集可翻页：记总数/has_more 并有加载更多', () => {
  assert(q.includes('pubHasMore'), '无 pubHasMore，第一页外挑不到')
  assert(q.includes('pubTotal'), '无 pubTotal，不明说共几本')
  assert(q.includes('loadMorePublicSeries'), '无加载更多函数')
  assert(/has_more/.test(q), '未接后端 has_more')
})

t('出题公开合集翻页失败留旧可重试、换词从第一页重来', () => {
  assert(q.includes('pubMoreError'), '翻页失败无明说/重试态')
  assert(/pubPage\.value\s*=\s*1/.test(q), '新搜索未重置页码')
})

t('专注热力图图例标分钟档位，不只少/多', () => {
  const legend = (focus.match(/<div class="heat-legend">[\s\S]*?<\/div>/) || [''])[0]
  assert(legend, '无图例')
  assert(legend.includes('分钟'), '图例未标分钟档位，只有少/多')
  assert(/25/.test(legend) && /120/.test(legend), '图例未标 25/120 分钟档')
})

t('热力图窄屏滚到最近：heatInit 须在 loading 关掉、格子渲染后跑', () => {
  // 截图实测 390 停在 1–6 月：heatInit 在 loading=true 时跑，
  // heatWrap 还没渲染（ref 为空），scrollLeft 永远没设上。
  const loadFn = focus.slice(focus.indexOf('async function load()'), focus.indexOf('async function restore()'))
  assert(loadFn.indexOf('loading.value=false') > -1 &&
    loadFn.indexOf('loading.value=false') < loadFn.indexOf('heatInit()'),
    'heatInit 仍在 loading 关闭前跑，窄屏滚不到最近月份')
})

t('守卫：月份刻度与既有合集翻页不回退', () => {
  assert(focus.includes('heatMonths') && focus.includes('heat-months'), '月份刻度没了')
  assert(series.includes('loadMore') && series.includes('hasMore'), '合集页翻页没了')
  assert(square.includes('loadMoreSeries') && square.includes('loadMoreSearchSeries'),
    '广场合集栏/搜索翻页没了')
})

console.log(pass + ' passed')
