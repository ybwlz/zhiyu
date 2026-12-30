<!-- 分享条（2026-12-26）：手机浏览器给「在 App 打开」，各端可复制
     分享链接。没装 App 不卡死——唤起失败就地给下载去处，正在看的
     内容不丢；未公开内容先提醒、不发链接（与 App 口径一致）。 -->
<template>
  <div class="oia-bar">
    <button v-if="showOpen" type="button" class="oia-open" @click="openApp">
      {{ $t('在 App 打开') }}
    </button>
    <button type="button" class="oia-copy" @click="copyLink">{{ $t('复制链接') }}</button>
    <span v-if="showDownload" class="oia-hint">
      {{ $t('没打开？可能还没装知屿 App，') }}<router-link :to="DOWNLOAD_PATH">{{ $t('去下载') }}</router-link>
    </span>
  </div>
</template>

<script setup>
import { ref, computed } from 'vue'
import toast from '@/utils/toast.js'
import { tryOpenApp, shareUrl, isMobileBrowser, DOWNLOAD_PATH } from '@/utils/openInApp.js'
import { t as tr } from '@/i18n/index.js'

const props = defineProps({
  kind: { type: String, required: true }, // note | series
  targetKey: { type: [String, Number], required: true },
  title: { type: String, default: '' },
  isPublic: { type: Boolean, default: true },
})

const showOpen = computed(() => isMobileBrowser())
const showDownload = ref(false)

function openApp() {
  showDownload.value = false
  tryOpenApp(props.kind, props.targetKey, {
    onFail: () => { showDownload.value = true },
  })
}

async function copyLink() {
  if (!props.isPublic) {
    toast.warning(props.kind === 'series'
      ? tr('这个合集还没有公开章节，链接发出去别人也打不开')
      : tr('这篇还没公开，链接发出去别人也打不开'))
    return
  }
  const url = shareUrl(props.kind, props.targetKey)
  if (!url) {
    toast.error(tr('链接没拼出来，稍后再试'))
    return
  }
  const text = props.title ? `${props.title}\n${url}` : url
  try {
    await navigator.clipboard.writeText(text)
    toast.success(tr('链接已复制'))
  } catch (e) {
    toast.error(tr('复制没成，可以手动复制地址栏链接'))
  }
}
</script>

<style scoped>
.oia-bar { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin: 12px 0 4px; }
.oia-open { border: 1px solid var(--brand-1); background: var(--brand-1); color: #fff;
  border-radius: 999px; padding: 7px 18px; cursor: pointer; font-size: var(--fs-sm);
  font-family: inherit; }
.oia-copy { border: 1px solid var(--border); background: transparent; color: var(--text1);
  border-radius: 999px; padding: 7px 18px; cursor: pointer; font-size: var(--fs-sm);
  font-family: inherit; }
.oia-hint { font-size: var(--fs-sm); color: var(--text2); }
.oia-hint a { color: var(--brand-1); }

/* mobile390-touch：复制链接钮手机上够高 */
@media (max-width: 768px) {
  .oia-copy { min-height: 40px; padding: 8px 16px; }
}

</style>
