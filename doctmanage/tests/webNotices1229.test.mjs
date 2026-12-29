// 网页通知中心复走（2026-12-29）：tab 未读徽标按类不重叠、空态有去处、
// 长系统标题截断、mention 带群名直达/评论定位、全部已读限本类、
// 翻页/刷新失败留旧、回前台刷新、游客唤登录守卫。
import fs from 'fs'
import assert from 'assert'
import { notiText, notiTarget } from '../src/utils/notiText.js'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
let pass = 0
const t = (name, fn) => { try { fn(); pass++; console.log('ok -', name) } catch (e) { console.log('FAIL -', name, ':', e.message); process.exitCode = 1 } }
const v = read('src/views/Notifications.vue')

t('分类 tab 带本类未读徽标且各类不重叠（分区求和=全部）', () => {
  assert(v.includes('unreadByType'), '缺 unreadByType')
  assert(v.includes('catUnread'), '缺 catUnread')
  assert(v.includes('nt-cat-badge'), 'tab 无未读徽标')
  // CATS types 分区：解析源码里每个 cat 的 types，断言无重复 type
  const cats = [...v.matchAll(/types: '([^']*)'/g)].map(m => m[1]).filter(Boolean)
  const all = cats.flatMap(s => s.split(','))
  assert.equal(new Set(all).size, all.length, '分类 types 有重叠会双计: ' + all)
  assert.equal(all.length, 18, '分类应覆盖全部 18 种通知（含导入完成/失败）: ' + all)
})
t('空态有去处（按类给 CTA，不留死胡同）', () => {
  assert(v.includes('emptyCta'), '空态无 CTA')
  assert(/cta-text="emptyCta|cta-text=|emptyCta\.label/.test(v))
})
t('长系统标题截断带省略号不撑爆行', () => {
  const s = notiText({ type: 'admin_notice', extra: JSON.stringify({ title: '长'.repeat(200) }) })
  assert(s.length <= 45 && s.endsWith('…'), 'admin 标题未截断: len=' + s.length)
  const w = notiText({ type: 'like', nickname: '名'.repeat(80), doc_title: '题'.repeat(80) })
  assert(w.length <= 60, '长昵称+长标题未截断: len=' + w.length)
})
t('群聊 mention 带群名且直达定位那条', () => {
  const n = { type: 'mention', nickname: '小明', extra: JSON.stringify({ kind: 'group', group_id: 3, message_id: 9, group_name: '高数讨论群' }) }
  assert.match(notiText(n), /高数讨论群/)
  assert.equal(notiTarget(n), '/zhiyu/messages?group=3&msg=9')
})
t('评论 mention 定位到那条评论', () => {
  const n = { type: 'mention', nickname: '小明', doc_id: 5, public_id: 'abc', doc_title: '笔记', extra: JSON.stringify({ comment_id: 77 }) }
  assert.equal(notiTarget(n), '/zhiyu/notes/abc?focus=comment&comment=77')
})
t('全部已读限本类不误清', () => {
  assert(v.includes("{ types: types.split(',') }"))
  assert(v.includes('本类全部已读'))
})
t('翻页失败留旧+可重试，刷新失败留旧列表明说', () => {
  assert(v.includes('moreError') && v.includes('更多通知没加载出来'))
  assert(v.includes('refreshError') && v.includes('还是上次的通知'))
})
t('回前台/断网恢复自动刷新（批量中不打断）', () => {
  assert(v.includes('visibilitychange') && v.includes('zhiyu:net-recovered'))
  assert(v.includes('!batch.value'))
})
t('游客唤登录不发注定 401 的请求', () => {
  assert(v.includes('登录后查看通知') && v.includes("redirect: '/zhiyu/notifications'"))
  assert(v.includes('if (!auth.isLogin)'))
})
console.log(pass + ' passed')
