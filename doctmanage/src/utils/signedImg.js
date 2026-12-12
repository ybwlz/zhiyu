// 私有图签名过期自动重签：全站 <img> 加载失败时，若是本站 /uploads/
// 私有文件，调 POST /api/uploads/sign 换新签再重试一次（聊天图、私密
// 笔记图、封面都覆盖）。无权换签的保持失败态，不循环重试。
import api from '@/utils/api.js'
import { needsResign } from '@/utils/webSync.js'

const pending = new Map() // 原地址 -> Promise<新地址|null>，同图多处只换一次

function resign(src) {
  if (!pending.has(src)) {
    pending.set(src, api.post('/uploads/sign', { urls: [src] })
      .then(r => (r.data && r.data.signed && r.data.signed[src]) || null)
      .catch(() => null)
      .finally(() => setTimeout(() => pending.delete(src), 60000)))
  }
  return pending.get(src)
}

export function installSignedImgResign() {
  document.addEventListener('error', async (e) => {
    const el = e.target
    if (!el || el.tagName !== 'IMG') return
    const src = el.getAttribute('src') || ''
    if (!needsResign(src, el.dataset.resigned === '1')) return
    if (!localStorage.getItem('kb_token')) return // 未登录换不了签
    el.dataset.resigned = '1'
    const fresh = await resign(src)
    if (fresh && fresh !== src) el.src = fresh
  }, true) // error 不冒泡，捕获阶段全站兜底
}
