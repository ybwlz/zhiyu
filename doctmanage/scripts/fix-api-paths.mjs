// 只回滚被误加前缀的 API 调用：api.*( '/zhiyu/xxx' ) → api.*( '/xxx' )
// 路由跳转（router.push / to=）保持 /zhiyu 前缀不动
import fs from 'node:fs'
import path from 'node:path'

const SRC = path.resolve('src')
// api.get/post/put/delete/patch( '/zhiyu/...' 或 `/zhiyu/...`
const re = /\bapi\.(get|post|put|delete|patch)(\s*\(\s*)(['"`])\/zhiyu\//g

let files = 0
let hits = 0

function walk(dir) {
  for (const ent of fs.readdirSync(dir, { withFileTypes: true })) {
    const p = path.join(dir, ent.name)
    if (ent.isDirectory()) {
      if (ent.name === 'node_modules') continue
      walk(p)
    } else if (/\.(vue|js)$/.test(ent.name)) {
      const src = fs.readFileSync(p, 'utf8')
      let n = 0
      const out = src.replace(re, (m, method, ws, q) => {
        n++
        return `api.${method}${ws}${q}/`
      })
      if (n > 0 && out !== src) {
        fs.writeFileSync(p, out)
        files++
        hits += n
        console.log(`${path.relative(process.cwd(), p)}: ${n}`)
      }
    }
  }
}

walk(SRC)
console.log(`\nReverted ${hits} API paths in ${files} files.`)
