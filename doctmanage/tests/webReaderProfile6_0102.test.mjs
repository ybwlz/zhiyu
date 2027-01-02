// 网页阅读/主页六走前端（2027-01-03 续接）：
// ①封禁主页后端下发 restricted，前端须认——不摆必失败的关注/好友/消息按钮，明说暂时不可用。
// ②自己笔记不摆评分入口（后端已拒自评，前端别让人填完才失败），明说不能给自己的笔记评分。
// ③评分提交防连点（busy 守卫）；作者已注销/受限时作者卡不摆关注/好友、不露空 @。
import fs from 'fs'
import assert from 'assert'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
let pass = 0
const t = (name, fn) => { try { fn(); pass++; console.log('ok -', name) } catch (e) { console.log('FAIL -', name, ':', e.message); process.exitCode = 1 } }
const profile = read('src/views/Profile.vue')
const reader = read('src/views/NoteReader.vue')

t('封禁主页 restricted 被前端认', () => {
  assert(/profile\.value\?\.restricted/.test(profile), 'profileRestricted 应包含 restricted')
  assert(profile.includes('这个账号暂时不可用'), '封禁态应明说暂时不可用（不直说封禁）')
})

t('自己笔记不摆评分入口', () => {
  assert(reader.includes('不能给自己的笔记评分'), '作者应看到明说而非评分按钮')
  assert(/v-if="!isMine"[^>]*@click="openRate"/.test(reader) || /<button v-if="!isMine" class="rate-btn"/.test(reader),
    '评分按钮应对作者隐藏')
})

t('评分提交防连点', () => {
  assert(/const submitRating = async \(\) => \{\s*if \(busy\.value\) return/.test(reader),
    'submitRating 入口应有 busy 守卫')
})

t('作者注销/受限时作者卡不摆关注好友、不露空@', () => {
  assert(reader.includes('authorRestricted'), '作者卡应有注销/受限判定')
  assert(/v-if="author\.username" class="author-uid"/.test(reader), 'username 为空不显示 @')
})

console.log(pass + ' passed')
