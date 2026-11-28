// 一次性脚本：给应用层路由字符串加 /zhiyu 前缀（官网层与 /api 不动）
// 用法: node scripts/prefix-app-routes.mjs
import fs from 'node:fs'
import path from 'node:path'

const SRC = path.resolve('src')
// 长的在前，避免 admin 抢先匹配 admin-panel
const APP_SEGS = [
  'admin-panel', 'admin', 'edit', 'settings', 'mall', 'messages', 'friends',
  'user', 'notes', 'docs', 'learn', 'review', 'activity', 'ai',
]
const segAlt = APP_SEGS.join('|')
// 引号内的 /seg 或 /seg/... ，且前面没有 zhiyu
const re = new RegExp(
  `(['"\`])/(?!zhiyu/)(${segAlt})(?=['"\`/?]|$)`,
  'g'
)

let changedFiles = 0
let totalHits = 0

function walk(dir) {
  for (const ent of fs.readdirSync(dir, { withFileTypes: true })) {
    const p = path.join(dir, ent.name)
    if (ent.isDirectory()) {
      if (ent.name === 'node_modules') continue
      walk(p)
    } else if (/\.(vue|js|ts)$/.test(ent.name)) {
      const src = fs.readFileSync(p, 'utf8')
      let n = 0
      const out = src.replace(re, (m, q, seg) => {
        n++
        return `${q}/zhiyu/${seg}`
      })
      // 模板串里的 `/docs/${` 这类（反引号）
      if (n > 0 && out !== src) {
        fs.writeFileSync(p, out)
        changedFiles++
        totalHits += n
        console.log(`${path.relative(process.cwd(), p)}: ${n}`)
      }
    }
  }
}

walk(SRC)
console.log(`\nDone. ${changedFiles} files, ${totalHits} replacements.`)
