// 2026-12-30 网页管理员第四刀回归（18 模块逐个点：390+1280+玄黑截图）：
// ①首次加载就失败时横幅谎称「下面是上次加载的数据」，下面其实空无一物；
//   只有真有旧数据才许这么说，没数据要明说暂时没数据可看。
// ②批量栏在列表顶部，往下翻勾选后批量按钮滚出屏幕，要回滚到顶才能点；
//   批量栏吸顶跟随。
// ③操作列 sticky 阴影常驻，1280 下没横滚也有一条莫名竖影把表格劈开；
//   改细分隔线。
// ④近 7 天折线 smooth 平滑造假峰（两天之间鼓出不存在的高点）；改直连数据点。
//   旧两图一饼删后留下的死 CSS（圆环/柱状/网格）一并清。
// ⑤知屿币流水类型筛是原生 select，玄黑下与全站分段栏不一致；改分段栏横滑。
// ⑥管理员模块「调整权限」实心主按钮抢眼、与操作列「取消」分居两格；
//   调整权限降为描边，「取消」说全「取消管理员」。
// ⑦侧栏定位用 scrollIntoView 会连带滚整个页面（深链尾部模块整页被拽下去）；
//   只滚导航容器本身。
import fs from 'fs'
import assert from 'assert'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
let pass = 0
const t = (name, fn) => { try { fn(); pass++; console.log('ok -', name) } catch (e) { console.log('FAIL -', name, ':', e.message); process.exitCode = 1 } }
const ap = read('src/views/AdminPanel.vue')

t('失败横幅只在真有旧数据时才说下面是上次数据', () => {
  const seg = ap.split('function failLoad')[1].split('async function runLoad')[0]
  assert(seg.includes('hasStaleData'), 'failLoad 应先查该模块有没有旧数据')
  assert(seg.includes('暂时没有可显示的数据'), '没旧数据要明说')
  assert(!seg.includes("。下面是上次加载的数据，可能不是最新的。'"), '不许无条件谎称有旧数据')
  // 每个列表模块都要在旧数据判定里有份，漏一个那个模块就永远说没数据
  for (const k of ['users', 'docs', 'audits', 'comments', 'coins', 'codes', 'notices', 'feedback', 'crash', 'admins', 'digests', 'ailogs', 'series', 'custompets', 'adminlogs', 'mall', 'dash'])
    assert(ap.includes(k + ':'), 'hasStaleData 缺 ' + k)
})

t('批量栏吸顶跟随', () => {
  const m = ap.match(/\.batch-bar \{([^}]*)\}/)
  assert(m && m[1].includes('position: sticky'), 'batch-bar 应 sticky')
  assert(m[1].includes('z-index'), 'sticky 批量栏要有层级压过表格')
})

t('操作列不再常驻阴影竖带', () => {
  const m = ap.match(/\.ap-table td\.ops, \.ap-table th\.ops-col \{([^}]*)\}/)
  assert(m && !m[1].includes('box-shadow'), 'ops 列不许常驻 box-shadow')
  assert(m[1].includes('border-left'), 'ops 列用细分隔线')
})

t('近7天折线不平滑造假峰、死图表CSS清掉', () => {
  assert(!ap.includes('smooth: true'), '折线不许 smooth')
  for (const c of ['.rings-row', '.ring-card', '.dash-grid', '.chart-row', '.bar-wrap'])
    assert(!ap.includes(c), '死 CSS 应删: ' + c)
})

t('知屿币流水类型筛改分段栏不用原生select', () => {
  assert(!ap.includes('<select v-model="coinReason"'), 'coinReason 不许原生 select')
  assert(ap.includes('coinReasonOptions') && ap.includes("coinReason = o.value"), '分段栏应遍历 coinReasonOptions 并赋值')
})

t('管理员调整权限描边、取消说全', () => {
  assert(ap.includes('class="ap-btn sm ghost" :aria-expanded="permEdit?.id === m.id"'), '调整权限应 ghost')
  assert(ap.includes(">{{ $t('取消管理员') }}</button>"), '取消应说全取消管理员')
})

t('侧栏定位只滚导航容器不拽整页', () => {
  assert(!ap.includes("scrollIntoView({ block: 'nearest'"), '不许 scrollIntoView 拽整页')
  assert(ap.includes('scrollNavToActive'), '应有只滚容器的定位')
})

console.log(pass + ' passed')
