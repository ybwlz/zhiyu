// 遗留组八网页侧（2026-12-28）：mention 跳转全入口一致。
// 改前：通知中心跳对了，但桌面顶栏/侧栏/手机顶栏三个小面板点
// 群聊 @ 跳到作者主页、评论 @ 只带 focus=mention 不定位评论；
// 评论已删/不在首屏时阅读页静默滚到评论框不说明；群已解散/被移出
// 时消息页误报「没加载出来」还每 6 秒重试。
import assert from 'node:assert'
import { readFileSync } from 'node:fs'
import { notiText, notiTarget } from '../src/utils/notiText.js'

const read = (p) => readFileSync(new URL('../' + p, import.meta.url), 'utf8')

// 群聊 mention：跳对应群，不跳作者主页；文案带群名
const gm = { type: 'mention', nickname: '小明', actor_public_id: 'u1',
  extra: JSON.stringify({ kind: 'group', group_id: 3, message_id: 9, group_name: '高数群' }) }
assert.equal(notiTarget(gm), '/zhiyu/messages?group=3&msg=9') // 带 message_id 定位那条（mentionloc 批）
assert.match(notiText(gm), /高数群/)
// 评论 mention：定位到那条评论
const cm = { type: 'mention', nickname: '小明', doc_id: 5, public_id: 'p5',
  extra: JSON.stringify({ kind: 'comment', comment_id: 7 }) }
assert.equal(notiTarget(cm), '/zhiyu/notes/p5?focus=comment&comment=7')
// comment/reply 同口径带 comment_id（extra 有才带）
assert.equal(notiTarget({ type: 'comment', doc_id: 5, public_id: 'p5',
  extra: JSON.stringify({ comment_id: 8 }) }), '/zhiyu/notes/p5?focus=comment&comment=8')
assert.equal(notiTarget({ type: 'reply', doc_id: 5, public_id: 'p5' }),
  '/zhiyu/notes/p5?focus=comment')
// 系统类展开不跳；无目标（内容已不在）回 null 让调用方明说，不乱跳主页
assert.equal(notiTarget({ type: 'admin_notice', extra: '{}' }), null)
assert.equal(notiTarget({ type: 'mention', actor_public_id: 'u1',
  extra: JSON.stringify({ kind: 'comment', comment_id: 7 }) }), null)
// 私信/好友/关注旧口径不变
assert.equal(notiTarget({ type: 'message', actor_public_id: 'u2' }), '/zhiyu/messages?with=u2')
assert.equal(notiTarget({ type: 'friend_request', actor_public_id: 'u2' }), '/zhiyu/friends?tab=friends')
assert.equal(notiTarget({ type: 'follow', actor_public_id: 'u2' }), '/zhiyu/user/u2')

// 四个入口共用 notiTarget，不再各写一份跳转
for (const f of ['src/views/Notifications.vue', 'src/components/NavBar.vue',
                 'src/shells/app/AppShell.vue', 'src/shells/mobile/MobileHeader.vue']) {
  assert.ok(read(f).includes('notiTarget'), f + ' 应共用 notiTarget 跳转')
}
// 跳转失效明说（通知中心）
assert.ok(read('src/views/Notifications.vue').includes('已经不在了'),
  '目标已不在时应明说')
// 阅读页：评论不在首屏续拉找，找不到明说
const reader = read('src/views/NoteReader.vue')
assert.ok(reader.includes('那条评论已经不在了'), '评论已删应明说')
assert.ok(reader.includes('around'), '定位评论应走 around 一次跳到所在页')
// 消息页：群已解散/不在群里明说，不误报没加载出来
const msg = read('src/views/Messages.vue')
assert.ok(msg.includes('不在这个群') || msg.includes('已不在'), '被移出群应明说')
assert.ok(msg.includes('解散'), '群已解散应明说')

console.log('webLegacy8Mention ok')
