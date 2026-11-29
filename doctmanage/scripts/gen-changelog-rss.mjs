// 从 Changelog.vue 同一份版本数据生成 RSS 2.0（doctmanage/public/changelog.xml）。
// 用法：每次在 Changelog.vue 里加新版本后运行一次：
//   node scripts/gen-changelog-rss.mjs
// 脚本会校验：解析出的条数、最新版与 package.json 一致，否则报错退出。
import { readFileSync, writeFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = join(dirname(fileURLToPath(import.meta.url)), '..')
const vue = readFileSync(join(root, 'src/views/Changelog.vue'), 'utf8')
const pkg = JSON.parse(readFileSync(join(root, 'package.json'), 'utf8'))

const esc = (s) =>
  s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;')

const vers = [...vue.matchAll(/version:\s*'([^']+)',\s*date:\s*'([^']+)'/g)].map((m) => ({
  version: m[1],
  date: m[2],
}))
const sums = [...vue.matchAll(/summary:\s*'((?:[^'\\]|\\.)*)'/g)].map((m) =>
  m[1].replace(/\\'/g, "'"),
)
if (!vers.length || vers.length !== sums.length) {
  throw new Error(`解析失败：版本 ${vers.length} 条，摘要 ${sums.length} 条`)
}
const items = vers.map((v, i) => ({ ...v, summary: sums[i] }))
if (items[0].version !== pkg.version) {
  throw new Error(`最新版不一致：日志 ${items[0].version} vs package.json ${pkg.version}`)
}

const pubDate = (d) => {
  const full = /^\d{4}-\d{2}-\d{2}$/.test(d) ? d : `${d}-01`
  return new Date(`${full}T00:00:00Z`).toUTCString()
}
const site = 'https://www.zhiyur.cn'
const xml = `<?xml version="1.0" encoding="UTF-8"?>
<!-- 由 scripts/gen-changelog-rss.mjs 从 src/views/Changelog.vue 生成；改日志后重新运行该脚本 -->
<rss version="2.0">
  <channel>
    <title>知屿更新日志</title>
    <link>${site}/changelog</link>
    <description>知屿知识库的每一次迭代，都记录在这里。</description>
    <language>zh-CN</language>
    <lastBuildDate>${pubDate(items[0].date)}</lastBuildDate>
${items
  .map(
    (v) => `    <item>
      <title>知屿 v${esc(v.version)}</title>
      <link>${site}/changelog#v${esc(v.version)}</link>
      <guid isPermaLink="true">${site}/changelog#v${esc(v.version)}</guid>
      <pubDate>${pubDate(v.date)}</pubDate>
      <description>${esc(v.summary)}</description>
    </item>`,
  )
  .join('\n')}
  </channel>
</rss>
`
writeFileSync(join(root, 'public/changelog.xml'), xml)
console.log(`RSS 已生成：${items.length} 条，最新 v${items[0].version}`)
