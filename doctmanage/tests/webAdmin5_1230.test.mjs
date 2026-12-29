// 2026-12-30 网页管理员第五刀回归（18 模块当站长走真路径：390+1280+玄黑截图）：
// ①390 翻下一页停在页面最底部（实测 scrollY 5325 不动），新一页要从头看；
//   换页成功回顶，同页刷新/操作后重查不许乱跳。
// ②390 表头隐藏后未勾选时全站没有「全选本页」入口（批量栏勾了才出现、
//   表头勾选框在手机上看不见），想批量得先随便勾一个才露出来。
// ③商城商品类型 nav_style/ai_quota/storage 没翻译，一律显「商品」看不出是什么。
// ④操作日志对象显「用户 x128」「兑换码 x10」，xN 是后端内部写法，要说人话。
// ⑤意见反馈回复草稿被刷新/翻页/标状态后的重查整表冲掉，写一半全没。
// ⑥备案未保存的编辑切走再回来被重新加载覆盖，改了一半悄悄变回旧值。
// ⑦批量逐条执行没进度（跨页勾几十项要点半天没动静），且执行中还能点
//   全选/清除选择把选择改乱。
// ⑧错误 toast 2.6 秒就消失，批量部分失败的长话没看完就没了；点一下能关。
// ⑨发通知/发币确认框不带内容摘要，手滑发错只能事后看历史。
// ⑩笔记预览加载失败把服务器原话直接拼进 v-html，没转义。
// ⑪知屿币流水类型筛缺一半真实类型（被点赞/被收藏/阅读奖励/购买笔记等
//   后端 REASON_LABELS 有、筛选里没有），那些流水永远筛不出来。
import fs from 'fs'
import assert from 'assert'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
let pass = 0
const t = (name, fn) => { try { fn(); pass++; console.log('ok -', name) } catch (e) { console.log('FAIL -', name, ':', e.message); process.exitCode = 1 } }
const ap = read('src/views/AdminPanel.vue')

t('换页成功回顶、同页重查不跳', () => {
  assert(ap.includes('function scrollTopIfPageChanged'), '应有换页回顶助手')
  // 每个分页 load 成功后都要走它（漏一个那个模块翻页还停在底部）
  const calls = (ap.match(/scrollTopIfPageChanged\(prevPage,/g) || []).length
  assert(calls >= 14, '分页 load 应普遍调用换页回顶，实际 ' + calls)
  const seg = ap.split('function scrollTopIfPageChanged')[1].split('\n}')[0]
  assert(seg.includes('prevPage !== page') || seg.includes('page !== prevPage'), '只有页码真变了才回顶')
})

t('390未勾选也有全选本页入口', () => {
  for (const sel of ['selUsers', 'selDocs', 'selAudits', 'selComments'])
    assert(ap.includes(`class="ap-btn sm ghost sel-all-mobile" v-if="!${sel}.count.value`),
      sel + ' 应有手机端全选入口（未勾选时）')
  assert(ap.includes('.sel-all-mobile { display: none; }'), '桌面端不重复露（表头已有勾选框）')
  const mobile = ap.split('@media (max-width: 900px)')[1]
  assert(mobile.includes('.sel-all-mobile'), '900 以下要把全选入口露出来')
})

t('商城商品类型全翻译', () => {
  const seg = ap.split('const goodsTypeLabel')[1].split('\n')[0]
  for (const [k, v] of [['nav_style', '导航栏样式'], ['ai_quota', 'AI 额度'], ['storage', '存储空间'], ['theme', '主题'], ['avatar_frame', '头像框'], ['badge', '徽章'], ['pin', '置顶']])
    assert(seg.includes(`${k}: '${v}'`), 'goodsTypeLabel 缺 ' + k)
})

t('操作日志对象xN说人话', () => {
  const seg = ap.split('const logTargetLabel')[1].split('\n}')[0]
  assert(seg.includes('共') && seg.includes('位用户'), 'x128 应显共多少位用户')
  assert(!seg.includes("`${t} ${l.target_id}`") || seg.includes('x'), '不许原样拼 xN')
})

t('反馈回复草稿不被重查冲掉', () => {
  const seg = ap.split('async function loadFeedback')[1].split('\nasync function')[0]
  assert(seg.includes('fbReply.value'), 'loadFeedback 应合并旧草稿')
  assert(!seg.includes('fbReply.value = Object.fromEntries(fbList.value.map'),
    '不许整表重建回复框（草稿全丢）')
})

t('备案未保存编辑不被重载覆盖', () => {
  assert(ap.includes('beianDirty'), '应跟踪备案未保存修改')
  const seg = ap.split('async function loadBeian')[1].split('\nconst savingBeian')[0]
  assert(seg.includes('beianDirty'), 'loadBeian 应在有未保存修改时保留编辑')
  assert(ap.includes('有未保存的修改'), '页面要明说有未保存修改')
})

t('批量有进度且执行中锁选择', () => {
  assert(ap.includes('batchProgress'), '批量应报进度')
  const seg = ap.split('async function runBatch')[1].split('\nasync function')[0]
  assert(seg.includes('batchProgress.value'), 'runBatch 应更新进度')
  assert((ap.match(/:disabled="batchBusy" @click="sel/g) || []).length >= 8,
    '批量栏全选/清除选择执行中要禁用')
})

t('错误toast停留更久且可点关', () => {
  const seg = ap.split('const toast =')[1].split('\n}')[0]
  assert(seg.includes("type === 'err'"), '错误 toast 应区别停留时长')
  assert(ap.includes('@click="dismissToast(t.id)"'), 'toast 点一下能关')
})

t('发通知/发币确认带内容摘要', () => {
  const segN = ap.split('async function sendNotice')[1].split('\n// ──')[0]
  assert(segN.includes('noticeContent.value.trim().slice'), '通知确认应带内容摘要')
  const segC = ap.split('async function grantCoins')[1].split('\nasync function')[0]
  assert(segC.includes('coinNote.value.trim()') && segC.includes('备注'), '发币确认应带备注')
})

t('预览失败原话转义后再进v-html', () => {
  const seg = ap.split('async function previewDoc')[1].split('\nasync function')[0]
  assert(seg.includes('escapeHtml'), '预览失败文案应转义')
})

t('币流水类型筛覆盖后端全部reason', () => {
  const seg = ap.split('const coinReasonOptions')[1].split(']')[0]
  for (const r of ['admin_grant', 'admin_deduct', 'checkin', 'focus_done', 'note_published',
    'note_liked', 'note_favorited', 'note_commented', 'note_received_comment',
    'note_rating', 'note_shared', 'read', 'first_comment', 'achievement',
    'redeem_code', 'note_buy', 'note_sold', 'mall_buy', 'exchange_badge',
    'exchange_ai_quota', 'exchange_pin'])
    assert(seg.includes(`value: '${r}'`), 'coinReasonOptions 缺 ' + r)
})

console.log(pass + ' passed')
