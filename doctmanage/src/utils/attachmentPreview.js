// 附件预览口径（2026-12-26）：笔记 attachment 有三种存法——
//   公开：attachments/<16hex>.<ext> 或 imports/<16hex>.<ext>（无前缀）
//   私密：后端 sign_doc_row 已换成 /uploads/...?exp=&sig= 签名 URL
// 以前阅读页无条件拼 '/uploads/' + attachment，私密附件变成
// /uploads//uploads/...?exp= 直接坏掉，预览判断 startsWith('imports/')
// 也让私密导入笔记的「查看原文件」消失。这里统一解析，不破坏签名。
import { t } from '../i18n/index.js'
const KIND = {
  image: ['png', 'jpg', 'jpeg', 'gif', 'webp', 'bmp'],
  document: ['pdf', 'doc', 'docx', 'xls', 'xlsx', 'ppt', 'pptx'],
  text: ['txt', 'csv', 'md', 'markdown', 'log'],
  video: ['mp4', 'webm', 'mov'],
  audio: ['mp3', 'wav', 'ogg', 'm4a'],
  archive: ['zip', 'rar', '7z', 'tar', 'gz'],
}
const LABEL = {
  image: '图片', document: '文档', text: '文本', video: '视频',
  audio: '音频', archive: '压缩包', other: '文件',
}

export function attachmentInfo(att, name) {
  const raw = String(att || '').trim()
  if (!raw) return null
  // 已是站内绝对路径（含签名）原样用；相对路径补 /uploads/；外链原样
  const url = raw.startsWith('/') || /^https?:\/\//i.test(raw) ? raw : '/uploads/' + raw
  const path = url.split(/[?#]/)[0]
  let ext = (path.split('.').pop() || '').toLowerCase()
  // 消息文件存储名可能不带扩展名（签名 URL 路径无后缀），按原文件名判类型，
  // URL 本身原样保留不拼改，签名不坏。
  const nameExt = (String(name || '').split('.').pop() || '').toLowerCase()
  const known = Object.values(KIND).flat()
  if (!known.includes(ext) && known.includes(nameExt)) ext = nameExt
  let kind = 'other'
  for (const [k, exts] of Object.entries(KIND)) if (exts.includes(ext)) { kind = k; break }
  return {
    url,
    ext,
    kind,
    label: (ext ? ext.toUpperCase() + ' ' : '') + t(LABEL[kind]),
    // document 走后端 /api/preview 转 PDF；image/text/video/audio 浏览器原生；
    // archive/other 不假装能预览，卡上明说并给下载。
    previewable: kind !== 'archive' && kind !== 'other',
  }
}

export function fmtFileSize(n) {
  const v = Number(n)
  if (!v || v <= 0) return ''
  if (v < 1024) return v + ' B'
  if (v < 1024 * 1024) return (v / 1024).toFixed(1).replace(/\.0$/, '') + ' KB'
  return (v / 1024 / 1024).toFixed(1).replace(/\.0$/, '') + ' MB'
}
