// 2026-12-26 管理后台第五刀 + 草稿箱行内按钮收纳回归测试
import fs from 'fs'
import assert from 'assert'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
let pass = 0
const t = (name, fn) => { try { fn(); pass++; console.log('ok -', name) } catch (e) { console.log('FAIL -', name, ':', e.message); process.exitCode = 1 } }

const ap = read('src/views/AdminPanel.vue')
const draft = read('src/views/DraftBox.vue')

t('无权限模块 URL 直达被拦回仪表盘（moderator ?mod=beian 不渲染表单）', () => {
  assert(ap.includes('canEnter'), '无 canEnter 模块守卫')
  assert(/canEnter\(qm\)/.test(ap), 'URL mod 未过守卫')
})
t('分页删空末页自动回上一页（不卡在假空态），分页条显总数', () => {
  assert(ap.includes('clampPage'), '无 clampPage 回页逻辑')
  assert(ap.includes('共 {{'), '分页条未显总数')
})
t('通知历史有分页且失败/加载中不装空', () => {
  assert(ap.includes('noticeTotal'), '通知历史无总数/分页')
  assert(/loadNoticeHistory\(noticePage/.test(ap), '通知历史分页未接')
  assert(!ap.includes('v-if="!noticeHistory.length"'), '通知历史空态仍无 loading/error 守卫')
})
t('兑换码可作废未使用的、复制失败明说', () => {
  assert(ap.includes('revokeCode'), '无作废兑换码入口')
  assert(ap.includes('复制没成功'), '复制失败仍静默')
})
t('已是管理员不再显示设管理员覆盖权限，封禁用户不设管理员', () => {
  assert(!ap.includes(`v-if="u.role !== 'admin'" class="ap-btn sm" @click="openManager(u)"`), 'moderator 仍可点设管理员覆盖权限')
  assert(/\.role === 'user' && ![^"]*\.banned/.test(ap), '设管理员未限定普通未封禁用户')
})
t('批量与单条操作防连点（处理中锁定）', () => {
  assert(ap.includes('batchBusy'), '批量无防连点')
  assert(ap.includes('opsBusy'), '单条操作无防连点')
})
t('拒绝原因必填：空着点确定明说且留在页内面板', () => {
  assert(ap.includes('请填写拒绝原因'), '拒绝原因空仍静默')
  assert(ap.includes('rejectState') && ap.includes('st.error'), '页内拒绝面板无必填校验')
})
t('发币搜人没找到/搜索失败明说，不装没反应', () => {
  assert(ap.includes('coinSearchState'), '发币搜索无状态')
  assert(ap.includes('没有找到这个用户'), '搜不到无提示')
  assert(ap.includes('搜索没成功'), '搜索失败无提示')
})
t('用户行操作收纳：封禁/解封+发币外露，设管理员/删除进更多菜单', () => {
  assert(ap.includes('moreMenu'), '用户行无更多菜单')
  assert(ap.includes('>更多<') || ap.includes('更多</button>'), '无更多按钮')
})
t('仪表盘最新注册/最新笔记可点直达对应模块', () => {
  assert(ap.includes('jumpToUser'), '最新注册不可点')
  assert(ap.includes('jumpToDoc'), '最新笔记不可点')
})
t('草稿箱行内只留完成外露，出题/闪卡/删除收进更多菜单', () => {
  assert(draft.includes('moreKey'), '草稿行无更多菜单')
  assert(draft.includes('>更多<') || draft.includes('更多</button>'), '草稿无更多按钮')
  // 外露区（box-acts 直接子按钮）不应再平铺出题/生成闪卡
  const acts = draft.match(/class="box-acts"[\s\S]*?<\/span>/)?.[0] || ''
  assert(!acts.includes('>出题<') && !acts.includes('>生成闪卡<'), '出题/闪卡仍平铺外露')
  assert(acts.includes('完成'), '主动作完成未外露')
})
t('仪表盘近 7 天用本地日期（不用 UTC，清晨不差一天）', () => {
  assert(!ap.includes('toISOString().slice(0, 10)'), 'trendDays 仍用 UTC 日期')
})
console.log(`\n${pass} passed`)
