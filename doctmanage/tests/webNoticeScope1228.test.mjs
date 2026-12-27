// 通知 types-scoped（2026-12-28）：分类页未读数与全部已读只算本类，
// 不连其他类/系统通知一起清；全部页旧口径。
import fs from 'fs'
import assert from 'assert'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
let pass = 0
const t = (name, fn) => { try { fn(); pass++; console.log('ok -', name) } catch (e) { console.log('FAIL -', name, ':', e.message); process.exitCode = 1 } }
const v = read('src/views/Notifications.vue')
t('分类页全部已读带 types 范围', () => assert(v.includes("{ types: types.split(',') }")))
t('分类页按钮/未读文案明说本类', () => { assert(v.includes('本类全部已读')); assert(v.includes('本类 ')) })
t('全部页仍不带 types 旧口径', () => assert(v.includes("types ? { types: types.split(',') } : undefined")))
console.log(pass + ' passed')
