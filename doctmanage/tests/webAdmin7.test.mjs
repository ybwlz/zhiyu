// 2026-12-26 管理后台第七刀回归测试
import fs from 'fs'
import assert from 'assert'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
let pass = 0
const t = (name, fn) => { try { fn(); pass++; console.log('ok -', name) } catch (e) { console.log('FAIL -', name, ':', e.message); process.exitCode = 1 } }

const ap = read('src/views/AdminPanel.vue')

t('反馈模块：菜单+列表+状态筛选+搜索传后端', () => {
  assert(ap.includes("id: 'feedback'"), '无反馈模块菜单')
  assert(/admin\/feedback'[^)]*q: fbQuery/.test(ap), '反馈搜索未传后端')
  assert(ap.includes('fbStatus'), '反馈无状态筛选')
  assert(ap.includes('没有符合条件的反馈'), '反馈搜索空态未明说')
})

t('反馈可改处理状态且防连点，崩溃日志可展开看', () => {
  assert(ap.includes('setFeedbackStatus'), '反馈无改状态操作')
  assert(/api\.patch\(`\/admin\/feedback\//.test(ap), '改状态未接 PATCH 接口')
  assert(ap.includes('has_crash_log'), '崩溃日志未提示')
  assert(ap.includes('loadCrashLog'), '崩溃日志不可展开')
})

t('仪表盘待处理反馈数可见且可点直达反馈模块', () => {
  assert(ap.includes('feedback_pending'), '仪表盘未显示待处理反馈数')
  assert(ap.includes("mod = 'feedback'"), '待处理反馈卡不可点直达')
})

t('确认/输入弹窗层级高于发币/权限弹窗（不再被盖住点不到）', () => {
  assert(/modal-mask top/.test(ap), '确认弹窗无更高层级类')
  assert(/\.modal-mask\.top\s*\{[^}]*z-index:\s*[4-9]\d\d/.test(ap), 'top 层 z-index 未高于 300')
})

t('备案未加载成功前不许保存（防空表单覆盖官网页脚）', () => {
  assert(ap.includes('beianLoaded'), '备案无已加载标记')
  assert(/:disabled="savingBeian \|\| !beianLoaded"/.test(ap), '保存按钮未在未加载时禁用')
})

t('权限保存/取消管理员/设管理员防连点', () => {
  assert(ap.includes('permSaving'), '权限保存无防连点')
  assert(/removeManager[\s\S]{0,200}withOpsBusy/.test(ap), '取消管理员无防连点')
  assert(/openManager[\s\S]{0,300}withOpsBusy/.test(ap), '设管理员无防连点')
})

t('通知选人搜索防竞态（慢的旧响应不盖新结果）', () => {
  assert(ap.includes('pickSeq'), '选人搜索无序号防竞态')
})

t('已过期兑换码不再给作废按钮', () => {
  assert(/codeStatus\(cd\)\.label !== '已过期'/.test(ap), '过期码仍可作废')
})

t('历史通知可展开看全文', () => {
  assert(ap.includes('noticeExpand'), '历史通知不可展开')
})

console.log(pass + ' passed')
