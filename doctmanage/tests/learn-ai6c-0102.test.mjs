// 网页学习/AI 六走 C 前端（2027-01-02）：
// ①AI 设置保存密钥后已自动启用，提示不许再说「打开开关就用它」。
// ②AI 记忆加载有序号守卫，旧响应不覆盖新状态；添加时输入被改过不清空新输入；
//   保存编辑时又改了字不吞；删一条时其它删除按钮不装死。
import fs from 'fs'
import assert from 'assert'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
let pass = 0
const t = (name, fn) => { try { fn(); pass++; console.log('ok -', name) } catch (e) { console.log('FAIL -', name, ':', e.message); process.exitCode = 1 } }
const settings = read('src/views/AiSettings.vue')
const memory = read('src/views/AiMemory.vue')

t('保存密钥提示与自动启用一致', () => {
  assert(!settings.includes('打开上面的开关就用它'), '保存后已自动启用，不该再让用户开开关')
  assert(settings.includes("tr('已改用你自己的密钥')"), '应明说已改用自己的密钥（已有英文词条）')
})

t('记忆加载序号守卫', () => {
  assert(/let loadSeq=0/.test(memory), 'load 应有序号')
  assert(/seq!==loadSeq/.test(memory), '旧响应应被丢弃')
})

t('添加记忆不吞新输入', () => {
  assert(/newText\.value\.trim\(\)===content/.test(memory), '只有输入没变才清空')
})

t('保存编辑不吞保存期间的新改动', () => {
  assert(/editingId\.value===it\.id&&editText\.value\.trim\(\)===content/.test(memory),
    '编辑框已切走或又改了字时不许关掉/覆盖')
})

t('删除进行中其它行按钮禁用而非装死', () => {
  assert(memory.includes(':disabled="busyId!==null"'), '删除中应禁用其它删除按钮')
})

console.log(pass + ' passed')

t('AI 设置加载成功离开加载中', () => {
  // apply() 会 loadSeq++ 作废旧请求，load 成功后不能再靠 seq===loadSeq 关 loading
  assert(/apply\(r\.data\);loadError\.value='';loading\.value=false/.test(settings),
    '加载成功应直接关 loading，否则整页永远卡在加载中')
})
