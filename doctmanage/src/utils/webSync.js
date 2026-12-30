import { t } from '../i18n/index.js'
// 网站版与 App 保存口径对齐（2026-12-12 第一片）：
// 新建先进草稿箱点「完成」转正；改已发布进修改稿点「更新发布」才替换
// 线上版；改未发布直接自动保存。纯函数供编辑器与测试共用。
export function saveMode({ isEdit, liveVisibility }) {
  if (!isEdit) return 'draft-box'
  return liveVisibility === 'public' ? 'edit-draft' : 'direct'
}
export function saveButtonLabel(mode) {
  return mode === 'draft-box' ? t('完成') : mode === 'edit-draft' ? t('更新发布') : t('保存')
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

/**
 * 自动保存竞态决策：保存开始时快照 snapAtSave，完成时当前快照 currentSnap。
 * 保存期间又打了字（两者不同）→ 本机暂存里是更新的内容，不能清；
 * 状态不能报「已保存」，必须再排一轮自动保存把新内容存掉。
 */
export function saveRaceDecision(snapAtSave, currentSnap) {
  const dirty = snapAtSave !== currentSnap
  return { clearLocalDraft: !dirty, dirty, reschedule: dirty }
}
