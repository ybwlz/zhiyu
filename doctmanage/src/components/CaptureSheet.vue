<!-- 采集面板：只负责「选来源」，面板里不另造编辑器。
     写笔记 → 直接开现有编辑器 /edit
     拍照   → 上传图片 → 开 /edit（图已插进正文）
     语音   → 即将上线（灰显）
     桌面网页版（居中弹窗形态）多一行「链接 / 文字」：手动粘贴链接或文字，存成笔记再进 /edit
     确认——网页版没有系统剪贴板直读能力时走降级：输入框手动粘贴，不抛错。
     手机端保持原来的底部 sheet 形态，链接行不显示（低频的文件/链接上传属于书房电脑端流程）。 -->
<template>
  <Transition name="cs-fade">
    <div v-if="open" class="cs-mask" @click.self="close">
      <div class="cs-sheet" role="dialog" aria-modal="true" :aria-label="$t('采集')" v-trap="close">
        <div class="cs-head">
          <span>{{ $t('采集') }}</span>
          <button class="cs-close" type="button" :aria-label="$t('关闭')" @click="close">✕</button>
        </div>

        <button class="cs-item" type="button" :disabled="busy" @click="writeNote">
          <span class="cs-ico"><AppIcon name="pen" /></span>
          <span class="cs-txt">
            <b>{{ $t('写笔记') }}</b>
            <i>{{ $t('打开编辑器，写正文、公式、代码') }}</i>
          </span>
          <span class="cs-arrow">→</span>
        </button>

        <button class="cs-item" type="button" :disabled="busy" @click="pickPhoto">
          <span class="cs-ico"><AppIcon name="camera" /></span>
          <span class="cs-txt">
            <b>{{ busy ? $t('上传中…') : $t('拍照') }}</b>
            <i>{{ $t('拍书、板书、试卷，存成图文笔记') }}</i>
          </span>
          <span class="cs-arrow">→</span>
        </button>

        <button class="cs-item is-disabled" type="button" disabled>
          <span class="cs-ico"><AppIcon name="mic" /></span>
          <span class="cs-txt">
            <b>{{ $t('语音') }}</b>
            <i>{{ $t('录一段，自动转文字') }}</i>
          </span>
          <span class="cs-soon">{{ $t('即将上线') }}</span>
        </button>

        <!-- 桌面网页版：链接 / 文字采集（手机 sheet 里不显示） -->
        <div class="cs-link-row">
          <input v-model="linkText" class="cs-link-input" type="text" :aria-label="$t('粘贴链接或文字，存成笔记')" :placeholder="$t('粘贴链接或文字，存成笔记…')" @keyup.enter="submitLink" />
          <button class="cs-link-paste" type="button" @click="pasteFromClipboard">{{ $t('粘贴') }}</button>
          <button class="cs-link-go" type="button" :disabled="!linkText.trim() || busy" @click="submitLink">{{ $t('存成笔记') }}</button>
        </div>

        <p v-if="err" class="cs-err">{{ err }}</p>
      </div>

      <!-- 拍照入口：capture 让手机直接开后置相机 -->
      <input ref="fileRef" type="file" accept="image/*" capture="environment" class="cs-file" @change="onPick" />
    </div>
  </Transition>
</template>

<script setup>
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import api from '@/utils/api.js'
import { useAuthStore } from '@/stores/auth.js'
import AppIcon from '@/design/AppIcon.vue'
import { t as tr } from '@/i18n/index.js'

const props = defineProps({ open: { type: Boolean, default: false } })
const emit = defineEmits(['update:open'])

const router = useRouter()
const auth = useAuthStore()
const fileRef = ref(null)
const busy = ref(false)
const err = ref('')
const linkText = ref('')

function close() { emit('update:open', false); err.value = '' }

// 链接 / 文字采集（桌面网页版）：走「上传→编辑器」同一通道（zhiyu_upload_new），
// 进 /edit 后用户确认再保存。链接存成 markdown 链接，纯文字直接当正文。
function submitLink() {
  if (!ensureLogin()) return
  const text = linkText.value.trim()
  if (!text) { err.value = tr('先粘贴链接或写点文字'); return }
  err.value = ''
  const title = tr('采集笔记') + ' ' + new Date().toLocaleString('zh-CN', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })
  const isUrl = /^https?:\/\/\S+$/.test(text)
  sessionStorage.setItem('zhiyu_upload_new', JSON.stringify({
    title,
    type: '',
    visibility: 'private',
    content: isUrl ? `[${text}](${text})` : text,
  }))
  linkText.value = ''
  emit('update:open', false)
  router.push('/zhiyu/edit')
}

// 剪贴板直读是网页端的可选能力：浏览器拒绝或不支持时不抛错，
// 只提示手动粘贴——输入框本身就是降级通道。
async function pasteFromClipboard() {
  err.value = ''
  try {
    const t = await navigator.clipboard?.readText?.()
    if (t) linkText.value = t
    else err.value = tr('剪贴板是空的，请手动粘贴')
  } catch (e) {
    err.value = tr('浏览器不允许直接读取剪贴板，请手动粘贴')
  }
}

function ensureLogin() {
  if (auth.isLogin) return true
  emit('update:open', false)
  router.push('/login')
  return false
}

// 写笔记：直接进编辑器，空页，用户自己写
function writeNote() {
  if (!ensureLogin()) return
  emit('update:open', false)
  router.push('/zhiyu/edit')
}

function pickPhoto() {
  if (!ensureLogin()) return
  err.value = ''
  fileRef.value?.click()
}

async function onPick(e) {
  const file = e.target.files?.[0]
  e.target.value = ''
  if (!file) return
  if (file.size > 2 * 1024 * 1024) {
    err.value = tr('图片不能超过 2MB（后端限制）')
    return
  }
  busy.value = true
  try {
    const fd = new FormData()
    fd.append('file', file)
    const up = await api.post('/upload/image', fd)
    const url = up.data?.url
    if (!url) throw new Error(tr('上传未返回地址'))

    // 图片直接进正文，落到编辑器确认后再保存（复用 Admin.vue 的上传->编辑器通道）
    const title = tr('拍照笔记') + ' ' + new Date().toLocaleString('zh-CN', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })
    sessionStorage.setItem('zhiyu_upload_new', JSON.stringify({
      title,
      type: '',
      visibility: 'private',
      content: `![${title}](${url})`,
    }))
    emit('update:open', false)
    router.push('/zhiyu/edit')
  } catch (e2) {
    err.value = tr(e2?.response?.data?.error || '') || e2?.message || tr('上传失败')
  } finally {
    busy.value = false
  }
}
</script>

<style scoped>
/* 默认（桌面网页版）：居中弹窗，约 480px 宽，暖纸底 + 细边框 + 柔和阴影 */
.cs-mask {
  position: fixed;
  inset: 0;
  z-index: 300;
  background: rgba(0, 0, 0, .42);
  backdrop-filter: blur(4px);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 20px;
}
.cs-sheet {
  width: 480px;
  max-width: calc(100vw - 40px);
  box-sizing: border-box;
  background: var(--bg-soft, #fff);
  border-radius: var(--r-lg);
  padding: var(--sp-4) 18px 20px;
  border: 1px solid var(--border);
  box-shadow: 0 24px 64px rgba(60, 42, 20, .28);
}
.cs-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: var(--sp-1) 2px var(--sp-3);
  font-size: 14px;
  font-weight: var(--fw-xbold);
  color: var(--text1);
}
.cs-close {
  border: none; background: transparent;
  color: var(--text2); font-size: var(--fs-base); cursor: pointer;
}

.cs-item {
  width: 100%;
  display: flex;
  align-items: center;
  gap: var(--sp-3);
  padding: 13px var(--sp-3);
  margin-bottom: var(--sp-2);
  border: 1px solid var(--border);
  border-radius: 14px;
  background: var(--bg-1, #fff);
  cursor: pointer;
  text-align: left;
  transition: transform .14s ease, border-color .14s ease;
}
.cs-item:active { transform: scale(.985); }
.cs-item.is-disabled { opacity: .5; cursor: not-allowed; }

.cs-ico { font-size: 21px; flex-shrink: 0; display: inline-flex; }
.cs-ico .app-ic { width: 21px; height: 21px; }
.cs-txt { display: flex; flex-direction: column; gap: 2px; flex: 1; min-width: 0; }
.cs-txt b { font-size: 14px; color: var(--text1); font-weight: var(--fw-bold); }
.cs-txt i { font-size: 11.5px; color: var(--text2); font-style: normal; }
.cs-arrow { color: var(--text2); font-size: 14px; }
.cs-soon {
  font-size: 10.5px;
  color: var(--text2);
  border: 1px solid var(--border);
  border-radius: 999px;
  padding: 2px var(--sp-2);
}
.cs-err {
  margin: 6px 2px 0;
  font-size: var(--fs-sm);
  color: var(--danger, #e5484d);
}
.cs-file { display: none; }

/* 链接 / 文字采集行（桌面弹窗专属）：输入框 + 粘贴 + 铜棕存成笔记按钮 */
.cs-link-row { display: flex; gap: var(--sp-2); margin: var(--sp-1) 0 var(--sp-2); }
.cs-link-input {
  flex: 1; min-width: 0;
  padding: 10px var(--sp-3);
  border-radius: 10px;
  border: 1px solid var(--border);
  background: var(--bg-1, #fff);
  color: var(--text1);
  font-size: 13.5px;
  outline: none;
}
.cs-link-input:focus { border-color: var(--brand-1); }
.cs-link-input::placeholder { color: var(--text2); }
.cs-link-paste {
  flex-shrink: 0;
  padding: 0 14px;
  border-radius: 10px;
  border: 1px solid var(--border);
  background: transparent;
  color: var(--text2);
  font-size: var(--fs-md);
  cursor: pointer;
}
.cs-link-paste:hover { color: var(--text1); border-color: var(--text1); }
.cs-link-go {
  flex-shrink: 0;
  padding: 0 var(--sp-4);
  border-radius: 10px;
  border: none;
  background: var(--brand-1);
  color: #fff;
  font-size: var(--fs-md);
  font-weight: var(--fw-bold);
  cursor: pointer;
  white-space: nowrap;
}
.cs-link-go:hover { background: color-mix(in srgb, var(--brand-1) 82%, #1a1a1c); }
.cs-link-go:disabled { opacity: .5; cursor: not-allowed; }

.cs-fade-enter-active, .cs-fade-leave-active { transition: opacity .2s ease; }
.cs-fade-enter-from, .cs-fade-leave-to { opacity: 0; }
.cs-fade-enter-active .cs-sheet, .cs-fade-leave-active .cs-sheet { transition: transform .22s ease; }
.cs-fade-enter-from .cs-sheet, .cs-fade-leave-to .cs-sheet { transform: translateY(12px); }

/* 手机端（≤900px）：恢复原来的底部 sheet 形态，链接行不显示 */
@media (max-width: 900px) {
  .cs-mask { align-items: flex-end; padding: 0; }
  .cs-sheet {
    width: 100%;
    max-width: none;
    border-radius: var(--r-xl) 20px 0 0;
    padding: var(--sp-3) 14px calc(20px + env(safe-area-inset-bottom, 0));
    border: none;
    border-top: 1px solid var(--border);
    box-shadow: none;
  }
  .cs-link-row { display: none; }
  .cs-fade-enter-from .cs-sheet, .cs-fade-leave-to .cs-sheet { transform: translateY(100%); }
}
</style>
