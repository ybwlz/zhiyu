// 2026-12-26 管理后台第六刀回归测试
import fs from 'fs'
import assert from 'assert'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
let pass = 0
const t = (name, fn) => { try { fn(); pass++; console.log('ok -', name) } catch (e) { console.log('FAIL -', name, ':', e.message); process.exitCode = 1 } }

const ap = read('src/views/AdminPanel.vue')

t('评论所属笔记可点：页内预览不跳出后台（第六刀改，跳出丢筛选/页码），预览里可打开阅读页，私密明说，已删明说不裸跳', () => {
  assert(ap.includes('doc_gone'), '评论行无笔记已删状态')
  assert(ap.includes('笔记已删除'), '已删笔记未明说')
  assert(ap.includes('打开阅读页'), '预览里无打开阅读页去处')
  assert(!ap.includes(`<router-link v-else-if="c.doc_visibility === 'public'"`), '公开笔记不许跳出后台')
  assert(ap.includes('私密笔记'), '私密笔记未明说')
})

t('AI 日志可按用户/页面搜索，摘要可按关键词搜索（传后端真过滤）', () => {
  assert(ap.includes('aiQuery'), 'AI 日志无搜索框状态')
  assert(/admin\/ai-logs'[^)]*q: aiQuery/.test(ap), 'AI 日志搜索未传后端')
  assert(ap.includes('dgQuery'), 'AI 摘要无搜索框状态')
  assert(/admin\/digests'[^)]*q: dgQuery/.test(ap), 'AI 摘要搜索未传后端')
  assert(ap.includes('没有符合条件的 AI 记录'), 'AI 日志搜索空态未明说')
  assert(ap.includes('没有符合条件的摘要'), 'AI 摘要搜索空态未明说')
})

t('备案保存前校验格式，错误明说且不丢输入', () => {
  assert(ap.includes('beianError'), '备案无校验错误状态')
  assert(ap.includes('validateBeian'), '备案无保存前校验')
  assert(ap.includes('备案号格式不对') || ap.includes('格式不对'), '校验错误未说人话')
})

t('合集后台模块：列表+隐藏/恢复（真接口，危险操作确认）', () => {
  assert(ap.includes("id: 'series'"), '无合集模块菜单')
  assert(ap.includes('/admin/series'), '合集未接后端接口')
  assert(ap.includes('hideSeries'), '合集无隐藏/恢复操作')
})

t('商城后台模块：商品上下架+订单只读（真接口）', () => {
  assert(ap.includes("id: 'mall'"), '无商城模块菜单')
  assert(ap.includes('/admin/mall/goods'), '商城商品未接后端接口')
  assert(ap.includes('/admin/mall/orders'), '商城订单未接后端接口')
  assert(ap.includes('toggleGoods'), '商品无上下架操作')
})

console.log(pass + ' passed')
