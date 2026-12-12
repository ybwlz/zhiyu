// 网站版与 App 保存口径对齐（2026-12-12 第一片）：
// 新建先进草稿箱点「完成」转正；改已发布进修改稿点「更新发布」才替换
// 线上版；改未发布直接自动保存。纯函数供编辑器与测试共用。
export function saveMode({ isEdit, liveVisibility }) {
  if (!isEdit) return 'draft-box'
  return liveVisibility === 'public' ? 'edit-draft' : 'direct'
}
export function saveButtonLabel(mode) {
  return mode === 'draft-box' ? '完成' : mode === 'edit-draft' ? '更新发布' : '保存'
}
// 私有文件签名链接：只认本站 /uploads/ 路径（相对或同源绝对）
export function isUploadUrl(src) {
  if (!src || typeof src !== 'string') return false
  if (src.startsWith('/uploads/')) return true
  try {
    const u = new URL(src)
    return u.pathname.startsWith('/uploads/')
  } catch { return false }
}
export function needsResign(src, alreadyRetried) {
  return !alreadyRetried && isUploadUrl(src)
}
