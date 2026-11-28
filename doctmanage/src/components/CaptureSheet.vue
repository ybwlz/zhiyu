<!-- 采集面板：只负责「选来源」，面板里不设任何输入框，不另造编辑器。
     写笔记 → 直接开现有编辑器 /edit
     拍照   → 上传图片 → 开 /edit（图已插进正文）
     语音   → 即将上线（灰显）
     低频的「文件 / 链接」上传不进手机采集面板，属于书房电脑端流程（见设计文档 §2.3）。 -->
<template>
  <Transition name="cs-fade">
    <div v-if="open" class="cs-mask" @click.self="close">
      <div class="cs-sheet">
        <div class="cs-head">
          <span>采集</span>
          <button class="cs-close" type="button" aria-label="关闭" @click="close">✕</button>
        </div>

        <button class="cs-item" type="button" :disabled="busy" @click="writeNote">
          <span class="cs-ico"><AppIcon name="pen" /></span>
          <span class="cs-txt">
            <b>写笔记</b>
            <i>打开编辑器，写正文、公式、代码</i>
          </span>
          <span class="cs-arrow">→</span>
        </button>

        <button class="cs-item" type="button" :disabled="busy" @click="pickPhoto">
          <span class="cs-ico"><AppIcon name="camera" /></span>
          <span class="cs-txt">
            <b>{{ busy ? '上传中…' : '拍照' }}</b>
            <i>拍书、板书、试卷，存成图文笔记</i>
          </span>
          <span class="cs-arrow">→</span>
        </button>

        <button class="cs-item is-disabled" type="button" disabled>
          <span class="cs-ico"><AppIcon name="mic" /></span>
          <span class="cs-txt">
            <b>语音</b>
            <i>录一段，自动转文字</i>
          </span>
          <span class="cs-soon">即将上线</span>
        </button>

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

const props = defineProps({ open: { type: Boolean, default: false } })
const emit = defineEmits(['update:open'])

const router = useRouter()
const auth = useAuthStore()
const fileRef = ref(null)
const busy = ref(false)
const err = ref('')

function close() { emit('update:open', false); err.value = '' }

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
    err.value = '图片不能超过 2MB（后端限制）'
    return
  }
  busy.value = true
  try {
    const fd = new FormData()
    fd.append('file', file)
    const up = await api.post('/upload/image', fd)
    const url = up.data?.url
    if (!url) throw new Error('上传未返回地址')

    // 图片直接进正文，落到编辑器确认后再保存（复用 Admin.vue 的上传->编辑器通道）
    const title = '拍照笔记 ' + new Date().toLocaleString('zh-CN', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })
    sessionStorage.setItem('zhiyu_upload_new', JSON.stringify({
      title,
      type: '',
      visibility: 'private',
      content: `![${title}](${url})`,
    }))
    emit('update:open', false)
    router.push('/zhiyu/edit')
  } catch (e2) {
    err.value = e2?.response?.data?.error || e2?.message || '上传失败'
  } finally {
    busy.value = false
  }
}
</script>

<style scoped>
.cs-mask {
  position: fixed;
  inset: 0;
  z-index: 300;
  background: rgba(0, 0, 0, .42);
  backdrop-filter: blur(4px);
  display: flex;
  align-items: flex-end;
}
.cs-sheet {
  width: 100%;
  background: var(--bg-soft, #fff);
  border-radius: 20px 20px 0 0;
  padding: 12px 14px calc(20px + env(safe-area-inset-bottom, 0));
  border-top: 1px solid var(--border);
}
.cs-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 4px 2px 12px;
  font-size: 14px;
  font-weight: 800;
  color: var(--text1);
}
.cs-close {
  border: none; background: transparent;
  color: var(--text2); font-size: 15px; cursor: pointer;
}

.cs-item {
  width: 100%;
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 13px 12px;
  margin-bottom: 8px;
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
.cs-txt b { font-size: 14px; color: var(--text1); font-weight: 700; }
.cs-txt i { font-size: 11.5px; color: var(--text2); font-style: normal; }
.cs-arrow { color: var(--text2); font-size: 14px; }
.cs-soon {
  font-size: 10.5px;
  color: var(--text2);
  border: 1px solid var(--border);
  border-radius: 999px;
  padding: 2px 8px;
}
.cs-err {
  margin: 6px 2px 0;
  font-size: 12px;
  color: var(--danger, #e5484d);
}
.cs-file { display: none; }

.cs-fade-enter-active, .cs-fade-leave-active { transition: opacity .2s ease; }
.cs-fade-enter-from, .cs-fade-leave-to { opacity: 0; }
.cs-fade-enter-active .cs-sheet, .cs-fade-leave-active .cs-sheet { transition: transform .22s ease; }
.cs-fade-enter-from .cs-sheet, .cs-fade-leave-to .cs-sheet { transform: translateY(100%); }
</style>
