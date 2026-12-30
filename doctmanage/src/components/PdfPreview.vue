<template>
  <Teleport to="body">
    <div class="pdf-preview" role="dialog" aria-modal="true" :aria-label="$t('原文件预览')" v-trap="() => $emit('close')">
      <header class="pv-head">
        <span class="pv-title"><AppIcon name="doc" /> {{ $t('原文件预览') }} · {{ $t(title) }}</span>
        <span v-if="status === 'ready'" class="pv-meta">
          {{ $t('第 {n} / {total} 页', { n: curPage, total: totalPages }) }}
        </span>
        <span class="pv-tools" v-if="status === 'ready'">
          <button type="button" class="pv-btn" :disabled="scale <= 0.8" @click="changeScale(-0.25)" :title="$t('缩小')">−</button>
          <span class="pv-zoom">{{ Math.round(scale * 100) }}%</span>
          <button type="button" class="pv-btn" :disabled="scale >= 2" @click="changeScale(0.25)" :title="$t('放大')">＋</button>
        </span>
        <button type="button" class="pv-close" :aria-label="$t('关闭 PDF 预览')" @click="$emit('close')" :title="$t('关闭 (Esc)')">✕</button>
      </header>

      <div ref="scrollEl" class="pv-body" @scroll="onScroll">
        <!-- 准备中：首次转码要几秒 -->
        <div v-if="status === 'loading'" class="pv-state">
          <p class="pv-state-t">{{ $t('正在准备原文件预览…') }}</p>
          <p class="pv-state-d">{{ $t('Word / PPT / Excel 首次打开需要转成 PDF，请稍等几秒') }}</p>
        </div>
        <!-- 失败：明确说原因，不假装成功 -->
        <div v-else-if="status === 'failed'" class="pv-state">
          <p class="pv-state-t">{{ $t('原文件预览失败') }}</p>
          <p class="pv-state-d">{{ errorMsg }}</p>
          <button type="button" class="pv-retry" @click="load">{{ $t('再试一次') }}</button>
          <a v-if="downloadUrl" class="pv-retry pv-dl" :href="downloadUrl" target="_blank" download>{{ $t('下载原文件') }}</a>
        </div>
        <!-- 就绪：按页懒渲染 -->
        <div v-else class="pv-pages">
          <div v-for="i in totalPages" :key="i" class="pv-page" :data-page="i">
            <div class="pv-page-no">{{ $t('第 {n} 页', { n: i }) }}</div>
            <canvas :ref="el => pageCanvases[i] = el"></canvas>
          </div>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<script setup>
import { ref, onMounted, onBeforeUnmount, nextTick } from 'vue'
import * as pdfjsLib from 'pdfjs-dist'
import PdfWorker from 'pdfjs-dist/build/pdf.worker.min.mjs?url'
import api from '@/utils/api.js'
import AppIcon from '@/design/AppIcon.vue'
import { t as tr } from '@/i18n/index.js'

pdfjsLib.GlobalWorkerOptions.workerSrc = PdfWorker

const props = defineProps({
  docId: { type: Number, default: 0 },
  // 消息文件等非笔记来源：直接给预览接口基路径（如 /preview/chat/group/9），
  // 元信息 GET 基路径、字节 GET 基路径 + /file，与笔记预览同口径。
  previewPath: { type: String, default: '' },
  // 转码失败时的下载回退（签名原文件链接原样用，不拼改）
  downloadUrl: { type: String, default: '' },
  title: { type: String, default: '原文件' },
})
const basePath = () => props.previewPath || ('/preview/' + props.docId)
const emit = defineEmits(['close'])

const status = ref('loading')   // loading | ready | failed
const errorMsg = ref('')
const totalPages = ref(0)
const curPage = ref(1)
const scale = ref(1)
const scrollEl = ref(null)
const pageCanvases = {}
const pageSizes = ref({})   // 页号 → {w, h}（scale=1 时的尺寸，用于占位，防懒渲染前高度塌陷）

let pdfDoc = null
let loadingTask = null
let observer = null
const rendered = new Set()
let renderToken = 0

const pageWidth = () => {
  const w = scrollEl.value ? scrollEl.value.clientWidth - 32 : 800
  return Math.min(w, 860)
}
// 某页在当前缩放下的 CSS 尺寸（占位与渲染共用）
const pageCssSize = (n) => {
  const s = pageSizes.value[n]
  if (!s) return null
  const w = pageWidth()
  return { w, h: Math.round(w * (s.h / s.w)) }
}

async function renderPage(n) {
  if (!pdfDoc || rendered.has(n + ':' + scale.value)) return
  const canvas = pageCanvases[n]
  if (!canvas) return
  rendered.add(n + ':' + scale.value)
  try {
    const page = await pdfDoc.getPage(n)
    const size = pageCssSize(n)
    if (!size) return
    const viewport = page.getViewport({ scale: scale.value * (size.w / page.getViewport({ scale: 1 }).width) })
    const dpr = Math.min(window.devicePixelRatio || 1, 2)
    canvas.width = Math.floor(viewport.width * dpr)
    canvas.height = Math.floor(viewport.height * dpr)
    canvas.style.width = Math.floor(viewport.width) + 'px'
    canvas.style.height = Math.floor(viewport.height) + 'px'
    await page.render({ canvasContext: canvas.getContext('2d'), viewport, transform: [dpr, 0, 0, dpr, 0, 0] }).promise
  } catch (e) {
    rendered.delete(n + ':' + scale.value)
    console.warn('[preview] page ' + n + ' render failed:', e)
  }
}

// 加载完成即给每页 canvas 定好 CSS 尺寸（空白占位），滚动高度先对，再懒渲染
function applyPlaceholders() {
  for (let n = 1; n <= totalPages.value; n++) {
    const canvas = pageCanvases[n]
    const size = pageCssSize(n)
    if (canvas && size) {
      canvas.style.width = Math.floor(size.w * scale.value) + 'px'
      canvas.style.height = Math.floor(size.h * scale.value) + 'px'
    }
  }
}

function observePages() {
  if (observer) observer.disconnect()
  observer = new IntersectionObserver((entries) => {
    for (const en of entries) {
      if (en.isIntersecting) renderPage(Number(en.target.dataset.page))
    }
  }, { root: scrollEl.value, rootMargin: '600px 0px' })
  nextTick(() => {
    document.querySelectorAll('.pv-page').forEach(el => observer.observe(el))
  })
}

function onScroll() {
  const el = scrollEl.value
  if (!el) return
  // 用 rect 比较：offsetTop 是相对 .pdf-preview 的（含顶栏高度），直接比 scrollTop 会偏 69px
  const elTop = el.getBoundingClientRect().top
  const line = elTop + el.clientHeight * 0.3
  const pages = el.querySelectorAll('.pv-page')
  let cur = 1
  for (const p of pages) {
    if (p.getBoundingClientRect().top <= line) cur = Number(p.dataset.page)
    else break
  }
  curPage.value = cur
}

async function changeScale(d) {
  scale.value = Math.round((scale.value + d) * 100) / 100
  rendered.clear()
  const token = ++renderToken
  await nextTick()
  if (token !== renderToken) return
  applyPlaceholders()
  observePages()
  // 当前页立即渲染，其余随滚动懒渲染
  renderPage(curPage.value)
}

async function load() {
  status.value = 'loading'
  errorMsg.value = ''
  try {
    const meta = await api.get(basePath(), { timeout: 120000 })
    if (meta.data.status === 'not_needed') {
      status.value = 'failed'
      errorMsg.value = tr(meta.data.message || '已有正文，无需查看原文件')
      return
    }
    if (meta.data.status === 'failed') {
      status.value = 'failed'
      errorMsg.value = tr(meta.data.message || '原文件转码失败，请稍后重试')
      return
    }
    if (meta.data.status !== 'ready') {
      status.value = 'failed'
      errorMsg.value = tr('暂不支持该格式的原文件预览')
      return
    }
    const buf = await api.get(basePath() + '/file', {
      responseType: 'arraybuffer', timeout: 120000,
    })
    loadingTask = pdfjsLib.getDocument({ data: buf.data })
    pdfDoc = await loadingTask.promise
    totalPages.value = pdfDoc.numPages
    // 先取每页尺寸（只读 viewport，不渲染），占位高度先对齐
    for (let i = 1; i <= totalPages.value; i++) {
      const pg = await pdfDoc.getPage(i)
      const vp = pg.getViewport({ scale: 1 })
      pageSizes.value[i] = { w: vp.width, h: vp.height }
    }
    status.value = 'ready'
    await nextTick()
    applyPlaceholders()
    observePages()
    renderPage(1)
  } catch (e) {
    status.value = 'failed'
    const msg = e.response?.data?.message || e.response?.data?.error || ''
    errorMsg.value = tr(msg || '网络异常或原文件不可用，请稍后重试')
  }
}

function onKey(e) {
  if (e.key !== 'Escape') return
  // 捕获阶段拦截：阅读器自己的 Esc 会退出阅读器，先拦住，只关预览
  e.stopPropagation()
  e.preventDefault()
  emit('close')
}

onMounted(() => {
  // 捕获阶段监听：比阅读器后注册的冒泡监听先跑，才能拦住它的 Esc 退出
  window.addEventListener('keydown', onKey, true)
  document.body.style.overflow = 'hidden'
  load()
})

onBeforeUnmount(() => {
  window.removeEventListener('keydown', onKey, true)
  document.body.style.overflow = ''
  if (observer) observer.disconnect()
  // destroy 在 loadingTask 上，不在 PDFDocumentProxy 上（pdfjs 5+/6.x）
  if (loadingTask && typeof loadingTask.destroy === 'function') {
    loadingTask.destroy().catch(() => {})
  }
  pdfDoc = null
  loadingTask = null
})
</script>

<style scoped>
.pdf-preview {
  position: fixed; inset: 0; z-index: 600;
  background: var(--bg, #f5efe2);
  display: flex; flex-direction: column;
  font-family: var(--font-body, inherit);
}
.pv-head {
  flex-shrink: 0; display: flex; align-items: center; gap: var(--sp-3);
  padding: 10px var(--sp-4); border-bottom: 1px solid var(--hairline, var(--border));
  background: var(--surface, #fffdf6);
}
.pv-title {
  font-family: var(--font-display, serif); font-size: var(--fs-base); font-weight: var(--fw-bold);
  color: var(--text1); display: inline-flex; align-items: center; gap: 6px;
  min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.pv-title .app-ic { width: 16px; height: 16px; color: var(--brand-1); flex-shrink: 0; }
.pv-meta { font-size: 12.5px; color: var(--text2); white-space: nowrap; }
.pv-tools { margin-left: auto; display: flex; align-items: center; gap: 6px; }
.pv-btn {
  width: 30px; height: 30px; border-radius: var(--r-sm); cursor: pointer;
  border: 1px solid var(--border); background: transparent; color: var(--text1);
  font-size: var(--fs-lg); line-height: 1;
}
.pv-btn:disabled { opacity: .4; cursor: default; }
.pv-btn:hover:not(:disabled) { border-color: var(--brand-1); color: var(--brand-1); }
.pv-zoom { font-size: 12.5px; color: var(--text2); min-width: 40px; text-align: center; }
.pv-close {
  width: 32px; height: 32px; border-radius: 50%; border: 1px solid var(--border);
  background: transparent; color: var(--text1); font-size: 14px; cursor: pointer;
}
.pv-close:hover { border-color: var(--brand-1); color: var(--brand-1); }
.pv-body { flex: 1; overflow-y: auto; padding: var(--sp-4); }
.pv-pages { display: flex; flex-direction: column; align-items: center; gap: 18px; }
.pv-page {
  background: #fff; border-radius: 6px; padding: 14px var(--sp-3) var(--sp-2);
  box-shadow: 0 2px 14px rgba(90, 60, 20, .12);
  max-width: 100%;
}
.pv-page-no { font-size: 11.5px; color: var(--text2); margin-bottom: var(--sp-2); text-align: center; }
.pv-page canvas { display: block; max-width: 100%; height: auto; }
.pv-state { text-align: center; padding: 22vh 20px 0; }
.pv-state-t { font-family: var(--font-display, serif); font-size: 18px; font-weight: var(--fw-bold); color: var(--text1); margin: 0 0 var(--sp-2); }
.pv-state-d { font-size: 13.5px; color: var(--text2); margin: 0; }
.pv-retry {
  margin-top: 18px; padding: 9px 22px; border-radius: 999px; cursor: pointer;
  border: 1px solid color-mix(in srgb, var(--brand-1) 55%, transparent);
  background: transparent; color: var(--brand-1); font-size: 13.5px;
}
.pv-retry:hover { background: color-mix(in srgb, var(--brand-1) 8%, transparent); }
.pv-dl { display: inline-block; margin-left: 10px; text-decoration: none; }
@media (max-width: 640px) {
  .pv-head { gap: var(--sp-2); padding: var(--sp-2) 10px; }
  .pv-meta { display: none; }
  .pv-body { padding: 10px var(--sp-2); }
  .pv-page { padding: var(--sp-2) 6px 6px; }
}
</style>
