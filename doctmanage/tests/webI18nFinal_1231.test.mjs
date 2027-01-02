import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync, readdirSync, statSync } from 'node:fs'
import { join, relative } from 'node:path'

// 网页英文残留全站扫（2026-12-31 收尾批）：英文模式关键页无界面中文残留。
// 口径：界面文案必须经 t()/$t() 且词典有译文；模板不许裸中文；
// 脚本里中文字符串要么是词典 key，要么在下面白名单里（服务端值比对、
// 正则、文件名、搜索关键词、用户内容格式等，逐条注明理由）。
// 用户内容（笔记标题/正文/昵称）不经 t()，不在本守卫范围。
const store = new Map()
globalThis.localStorage = {
  getItem: (k) => (store.has(k) ? store.get(k) : null),
  setItem: (k, v) => store.set(k, String(v)),
  removeItem: (k) => store.delete(k),
}
Object.defineProperty(globalThis, 'navigator', { value: { language: 'en-US' }, configurable: true })
const { t, setLanguage, EN, whenEnReady} = await import('../src/i18n/index.js')
await whenEnReady() // 词典动态加载（2026-12-31），断言英文前先等就绪
globalThis.document = { documentElement: { lang: '' } }

const SRC = new URL('../src/', import.meta.url).pathname
const unesc = (s) => s.replace(/\\\\/g, '\x00').replace(/\\'/g, "'").replace(/\\"/g, '"').replace(/\\n/g, '\n').replace(/\x00/g, '\\')
function walk(d, out = []) {
  for (const n of readdirSync(d)) {
    const p = join(d, n)
    if (statSync(p).isDirectory()) { if (n !== 'node_modules') walk(p, out) }
    else if (/\.(vue|js)$/.test(n)) out.push(p)
  }
  return out
}
const files = walk(SRC).filter((f) => !f.includes('/i18n/'))
const stripComments = (src) => src
  .replace(/<!--[\s\S]*?-->/g, '')
  .replace(/\/\*[\s\S]*?\*\//g, '')
  .split('\n').map((l) => l.replace(/(^|\s)\/\/.*$/, '$1')).join('\n')

// 白名单：不是界面文案的中文字符串（精确匹配）
const ALLOW = new Set([
  '知屿', // 品牌名，英文模式保留原文（词典里也有 Zhiyu 译法供整句用）
  '屿', // logo 单字
  '注销', // 注销确认词：用户须原样输入这两个字，后端也按此校验
  '知屿安装器.exe', // 服务端下载文件名，改名就下不到
  '[语音] ', '秒', // 语音消息 content 存储格式（[语音] N秒），显示时另行翻译
  '路线图', // 按用户笔记标题找学习路线图的匹配词（用户内容）
  '图表渲染失败', // console.error，不上屏
  '加粗', // 条款段落加粗判定匹配词
  // 服务端下发值的比对（显示走 $t(动态值) 词典映射，比对必须用原文）
  '好友', '待处理', '申请中', '发布', '已过期', '宠物', '全部', '主题', '装扮', '权益',
  '签到', '专注', // earnRuleAction 按服务端规则名 includes 匹配
  '批准', '拒绝', // webMcpConfirm 拼 key 用（批准失败…/拒绝失败…整句在词典）
  '验证码已过期', '错误次数过多', // Login 按服务端原文匹配重置倒计时（显示经词典映射）
  // 商城搜索别名串（webSync4 goodsSearchText）：中英双写供两种语言搜分类词，不上屏
  '主题 theme', '装扮 头像框 frame', '装扮 徽章 badge', '装扮 导航栏 导航 nav',
  '权益 额度 credits', '权益 置顶 pin', '权益 扩容 存储 storage', '宠物 伙伴 pet',
  '中', // 粗细档位名（细/中/粗）——中与方位词同形，渲染处经 $t 映射，见 en-final
])

test('全站 $t/t/tr 中文 key 词典零缺译', () => {
  const missing = []
  for (const f of files) {
    const src = stripComments(readFileSync(f, 'utf8'))
    for (const m of src.matchAll(/(?:\$t|\bt|\btr)\(\s*'((?:[^'\\]|\\.)*)'/g)) {
      const k = unesc(m[1])
      if (/[一-鿿]/.test(k) && !(k in EN)) missing.push(`${relative(SRC, f)}: ${k}`)
    }
    for (const m of src.matchAll(/(?:\$t|\bt|\btr)\(\s*"((?:[^"\\]|\\.)*)"/g)) {
      const k = unesc(m[1])
      if (/[一-鿿]/.test(k) && !(k in EN)) missing.push(`${relative(SRC, f)}: ${k}`)
    }
  }
  assert.deepEqual(missing, [], `缺译 ${missing.length} 条:\n` + missing.slice(0, 40).join('\n'))
})

test('全站模板无裸中文文本（logo 单字除外）', () => {
  const bad = []
  for (const f of files.filter((x) => x.endsWith('.vue'))) {
    const src = stripComments(readFileSync(f, 'utf8'))
    const tpl = (src.match(/<template>([\s\S]*?)<\/template>/) || [, ''])[1]
    let bare = tpl.replace(/\$t\(\s*'(?:[^'\\]|\\.)*'/g, '$t(').replace(/\$t\(\s*"(?:[^"\\]|\\.)*"/g, '$t(')
    bare = bare.replace(/'((?:[^'\\]|\\.)*)'|"((?:[^"\\]|\\.)*)"|`((?:[^`\\]|\\.)*)`/g, "''")
    for (const line of bare.split('\n')) {
      const text = line.replace(/\{\{[\s\S]*?\}\}/g, '').replace(/<[^>]*>/g, ' ').trim()
      if (/[一-鿿]/.test(text) && !ALLOW.has(text)) bad.push(`${relative(SRC, f)}: ${text.slice(0, 80)}`)
    }
  }
  assert.deepEqual(bad, [], `模板裸中文 ${bad.length} 处:\n` + bad.slice(0, 40).join('\n'))
})

test('脚本中文字符串都是词典 key 或白名单（界面文案不许绕过翻译层）', () => {
  const bad = []
  for (const f of files) {
    let src = stripComments(readFileSync(f, 'utf8'))
    // .vue 只扫 script 段的引号串；模板属性串由裸文本+缺译两条守卫覆盖
    if (f.endsWith('.vue')) {
      const m = src.match(/<script[^>]*>([\s\S]*?)<\/script>/)
      src = m ? m[1] : ''
    }
    for (const m of src.matchAll(/'((?:[^'\\]|\\.)*)'|"((?:[^"\\]|\\.)*)"|`((?:[^`\\]|\\.)*)`/g)) {
      const s = unesc(m[1] ?? m[2] ?? m[3] ?? '')
      if (!/[一-鿿]/.test(s) || s in EN || ALLOW.has(s)) continue
      if (s.includes('${') || s.includes('tr(') || s.includes('$t(')) continue // 模板串/嵌套引号伪串，key 由缺译守卫覆盖
      if (/[a-z]{3,} [a-z]{3,}/.test(s) && s.includes(' ')) continue // 设置搜索关键词串（不上屏）
      if (/^[\^$\\|()[\]{}.*+?/]/.test(s) || s.includes('\\s') || s.includes('(?:')) continue // 正则
      bad.push(`${relative(SRC, f)}: ${s.slice(0, 80)}`)
    }
  }
  assert.deepEqual(bad, [], `未译脚本中文串 ${bad.length} 条:\n` + [...new Set(bad)].slice(0, 50).join('\n'))
})

test('条款全部段落经 $t 渲染且词典零缺译（余段不再留中文）', async () => {
  const { TERMS_SECTIONS, PRIVACY_SECTIONS } = await import('../src/constants/legal.js')
  const missing = []
  for (const secs of [TERMS_SECTIONS, PRIVACY_SECTIONS]) {
    for (const sec of secs) {
      if (!(sec.title in EN)) missing.push('标题: ' + sec.title)
      for (const p of sec.paras) if (!(p in EN)) missing.push('段落: ' + p.slice(0, 40))
    }
  }
  assert.deepEqual(missing, [])
  for (const f of ['views/LegalPage.vue', 'views/Login.vue']) {
    const src = readFileSync(join(SRC, f), 'utf8')
    assert.ok(!/j === 0 \? \$t\(p\) : p|i === 0 \? \$t\(p\) : p/.test(src), `${f} 仍是首段译余段中文`)
    assert.ok(src.includes('$t(p)'), `${f} 段落未全译`)
  }
})

test('服务端错误文案经词典映射（humanError 不原样露中文）', () => {
  const src = readFileSync(join(SRC, 'utils/humanError.js'), 'utf8')
  assert.ok(/return tr\(msg\)/.test(src), 'humanError 未把服务端 msg 过词典')
})

test('英文长文案窄屏不挤爆设置行（flex-wrap）', () => {
  const src = readFileSync(join(SRC, 'views/Settings.vue'), 'utf8')
  assert.ok(/\.set-row \{[^}]*flex-wrap: wrap/.test(src), 'set-row 未允许换行')
  assert.ok(/\.seg-pick \{[^}]*min-width: 0/.test(src), 'seg-pick 未允许收缩')
})

test('英文模式关键残留文案已译、中文模式不回归', () => {
  setLanguage('en')
  for (const zh of ['裁剪头像', '书签', '采集', '编辑资料', '钢笔', '原文件预览', '发现新版本', '立即更新', '退出知屿？', '上传文件', '大图预览', '精选', '粘贴链接或文字，存成笔记…']) {
    assert.ok(zh in EN, `词典缺: ${zh}`)
    assert.ok(!/[一-鿿]/.test(t(zh)), `${zh} 未译: ${t(zh)}`)
  }
  setLanguage('zh')
  assert.equal(t('裁剪头像'), '裁剪头像')
  assert.equal(t('发现新版本'), '发现新版本')
  // 缺译回退中文原文，永不露 key
  setLanguage('en')
  assert.equal(t('不存在的词条xyz'), '不存在的词条xyz')
  setLanguage('zh')
})
