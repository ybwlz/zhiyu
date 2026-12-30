import { t as tr } from '../i18n/index.js'
// 网站版 MCP「能看哪些文件夹」纯函数（可单测）。
// 口径与 App/后端一致：folder_ids 空 = 不限（能看全部）；非空只认勾选的
// 文件夹本身，子文件夹不自动带上，要单独勾；未分类笔记在限定后也看不到。
export function flattenFolders(tree) {
  const out = []
  const walk = (nodes, depth) => {
    if (!Array.isArray(nodes)) return
    for (const n of nodes) {
      const id = Number(n?.id)
      if (!Number.isInteger(id) || id <= 0) continue
      out.push({ id, name: String(n.name || tr('未命名文件夹')), depth })
      walk(n.children, depth + 1)
    }
  }
  walk(tree, 0)
  return out
}

export function scopeSummary(folderIds, flat) {
  const ids = [...new Set((folderIds || []).map(Number).filter((x) => Number.isInteger(x) && x > 0))]
  if (!ids.length) return tr('能看全部文件夹')
  const names = ids.map((id) => (flat || []).find((f) => f.id === id)?.name).filter(Boolean)
  return names.length
    ? tr('只看 {a} 个文件夹：{b}', { a: ids.length, b: names.join('、') })
    : tr('只看 {a} 个文件夹', { a: ids.length })
}

export function toggleFolderId(selected, id) {
  const cur = [...(selected || [])]
  const i = cur.indexOf(id)
  if (i >= 0) cur.splice(i, 1)
  else cur.push(id)
  return cur
}

// 按文件夹树顺序归一，并丢掉已删文件夹的编号，免得保存时后端报「只能选自己的文件夹」。
export function normalizeSelected(ids, flat) {
  const want = new Set((ids || []).map(Number))
  return (flat || []).filter((f) => want.has(f.id)).map((f) => f.id)
}

export function scopePayload(selected) {
  return { folder_ids: [...new Set((selected || []).map(Number).filter((x) => Number.isInteger(x) && x > 0))] }
}

export function isScopeDirty(a, b) {
  const sa = scopePayload(a).folder_ids.sort((x, y) => x - y)
  const sb = scopePayload(b).folder_ids.sort((x, y) => x - y)
  return sa.length !== sb.length || sa.some((v, i) => v !== sb[i])
}

// 新建接入载荷：建之前先勾范围，一个不勾 folder_ids=[] 就是全部。
export function createPayload(name, days, selected) {
  return {
    name: String(name || '').trim() || tr('默认'),
    expires_days: days ?? null,
    folder_ids: scopePayload(selected).folder_ids,
  }
}
