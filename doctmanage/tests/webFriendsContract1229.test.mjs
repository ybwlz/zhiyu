// 2026-12-29 好友契约核补：他人主页/阅读页加好友按钮态与后端 state 对齐
import fs from 'fs'
import assert from 'assert'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
let pass = 0
const t = (name, fn) => { try { fn(); pass++; console.log('ok -', name) } catch (e) { console.log('FAIL -', name, ':', e.message); process.exitCode = 1 } }
const profile = read('src/views/Profile.vue')
const reader = read('src/views/NoteReader.vue')
const friends = read('src/views/Friends.vue')

t('他人主页四态按钮齐：已是好友/申请中/待你处理/+加好友', () => {
  for (const s of ["friend_state === 'accepted'", "friend_state === 'outgoing'", "friend_state === 'incoming'", '+ 加好友'])
    assert(profile.includes(s), '缺 ' + s)
})
t('他人主页 409 同步后端 friend_state，不停在 +加好友', () => {
  assert(profile.includes('e.response?.data?.friend_state'), '未同步 409 状态')
})
t('阅读页 auto_accepted 显已是好友、409 按 state 同步', () => {
  assert(reader.includes("res.data?.auto_accepted ? '好友'"), 'auto_accepted 仍误显申请中')
  assert(reader.includes("e.response?.data?.state"), '409 未同步')
})
t('好友页发现列表四态齐', () => {
  for (const s of ['已是好友', '申请中', '待你处理', '+ 加好友'])
    assert(friends.includes(s), '缺 ' + s)
})
console.log(pass + ' passed')
