<template>
  <Transition name="upd-fade">
    <div v-if="show && data" class="update-notice">
      <div class="upd-icon"><AppIcon name="sparkles" /></div>
      <div class="upd-body">
        <div class="upd-title">{{ $t('发现新版本') }}<span v-if="data.build?.windows"> build {{ data.build.windows }}</span><span v-else> v{{ data.version }}</span></div>
        <div class="upd-notes" v-if="!downloading">{{ notesText }}</div>
        <div v-else class="upd-progress">
          <div class="upd-bar"><div class="upd-fill" :style="{ width: pct + '%' }"></div></div>
          <div class="upd-pct">{{ pct }}% · {{ pct >= 100 ? $t('正在重启应用…') : $t('正在下载更新…') }}</div>
        </div>
      </div>
      <div class="upd-actions" v-if="!downloading">
        <button class="upd-btn" @click="startDownload">{{ $t('立即下载') }}</button>
        <button class="upd-btn ghost" @click="dismiss">{{ $t('暂不更新') }}</button>
      </div>
      <div class="upd-actions" v-else>
        <button class="upd-btn ghost" @click="paused ? resume() : pause()">{{ paused ? $t('继续') : $t('暂停') }}</button>
        <button class="upd-btn ghost" @click="cancel">{{ $t('取消') }}</button>
      </div>
    </div>
  </Transition>
</template>

<script setup>
import { ref, computed, onMounted, onUnmounted } from 'vue'
import AppIcon from '@/design/AppIcon.vue'
import { dismissKey, isNewer } from '@/buildInfo.js'
import { t as tr } from '@/i18n/index.js'

const show = ref(false)
const data = ref(null)
const downloading = ref(false)
const paused = ref(false)
const pct = ref(0)
// version.json 的 notes 是全量历史数组（几十条），直接渲染是整墙 JSON；
// 只显最新一条（失败时塞进来的错误文案是字符串，照常显）
const notesText = computed(() => {
  const n = data.value?.notes
  if (Array.isArray(n)) return tr(n[0] || '')
  return tr(n || '')
})

function dismiss() {
  show.value = false
  // “不再提醒”按 version+build 存（如 1.15.0-11），只存 version 会把同版本的新 build 也静默掉
  try { localStorage.setItem('kb-update-dismissed', dismissKey(data.value)) } catch (e) {}
}
function downloadUrl() {
  // version.json 里没有 url 字段，只有 win_url（电脑版）/ apk_url（安卓）；
  // 直接读 data.url 会是空、按钮点下去静默退出（1.14.11 电脑版实测）。
  return data.value?.url || data.value?.win_url || ''
}
async function startDownload() {
  if (!window.desktop?.downloadUpdate) return
  const url = downloadUrl()
  if (!url) {
    data.value = { ...data.value, notes: tr('没有可用的更新下载地址，请到官网手动下载') }
    return
  }
  downloading.value = true
  paused.value = false
  pct.value = 0
  const r = await window.desktop.downloadUpdate(url).catch((e) => ({ ok: false, error: e.message }))
  if (r && r.ok === false && !r.paused && !r.cancelled) {
    downloading.value = false
    data.value = { ...data.value, notes: tr('下载失败：{err}', { err: tr(r.error || '网络异常') }) }
  }
}
function pause() {
  window.desktop?.pauseUpdate?.()
}
async function resume() {
  paused.value = false
  const url = downloadUrl()
  if (!url) {
    paused.value = true
    data.value = { ...data.value, notes: tr('没有可用的更新下载地址，请到官网手动下载') }
    return
  }
  const r = await window.desktop.downloadUpdate(url).catch((e) => ({ ok: false, error: e.message }))
  if (r && r.ok === false && !r.paused && !r.cancelled) {
    paused.value = true
    data.value = { ...data.value, notes: tr('继续下载失败：{err}', { err: tr(r.error || '网络异常') }) }
  }
}
function cancel() {
  window.desktop?.cancelUpdate?.()
}

let timer = null
onMounted(() => {
  if (!window.desktop) return
  // 手机版不做应用内更新（APK 到下载页手动更新），不弹无用提示
  if (/Android/i.test(navigator.userAgent)) return
  const dismissed = localStorage.getItem('kb-update-dismissed')
  // 有新版 = version 更新，或 version 相同但 Windows build 更大（见 buildInfo.js 的 isNewer）；
  // “不再提醒”按 version+build 比对，旧 build 的忽略记录挡不住新 build
  const offer = (d) => {
    if (d && isNewer(d) && dismissKey(d) !== dismissed) {
      data.value = d
      show.value = true
    }
  }
  window.desktop.onUpdateAvailable?.((d) => offer(d))
  window.desktop.onUpdateProgress?.((v) => {
    if (v && typeof v === 'object') {
      pct.value = Math.round(v.pct || 0)
      if (v.paused) { paused.value = true; downloading.value = true }
    }
  })
  window.desktop.onUpdateCancelled?.(() => {
    downloading.value = false
    paused.value = false
    pct.value = 0
  })
  // 启动即自动检测新版本，之后每 6 小时复查一次
  const check = async () => {
    try { offer(await window.desktop.checkUpdate?.()) } catch (e) { /* 网络异常忽略 */ }
  }
  check()
  timer = setInterval(check, 6 * 60 * 60 * 1000)
})
onUnmounted(() => { if (timer) clearInterval(timer) })
</script>

<style scoped>
.update-notice {
  position: fixed;
  right: 96px;
  bottom: 24px;
  z-index: 2147483002;
  display: flex;
  align-items: center;
  gap: var(--sp-3);
  max-width: 420px;
  padding: 14px var(--sp-4);
  border-radius: 14px;
  background: var(--card-bg, var(--bg));
  border: 1px solid var(--border);
  box-shadow: 0 12px 40px rgba(0, 0, 0, .35);
}
.upd-icon { font-size: 22px; flex-shrink: 0; display: inline-flex; color: var(--brand-1); }
.upd-icon .app-ic { width: 22px; height: 22px; }
.upd-body { flex: 1; min-width: 0; }
.upd-title { font-size: 14px; font-weight: var(--fw-bold); color: var(--text1); margin-bottom: 3px; }
.upd-notes {
  font-size: var(--fs-sm); color: var(--text2); line-height: 1.5;
  overflow: hidden; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical;
}
/* 下载进度 */
.upd-progress { min-width: 190px; }
.upd-bar {
  height: 6px; border-radius: 999px;
  background: color-mix(in srgb, var(--text2) 18%, transparent);
  overflow: hidden; margin: var(--sp-1) 0 6px;
}
.upd-fill {
  height: 100%; border-radius: 999px;
  background: linear-gradient(90deg, var(--brand-1), var(--brand-2));
  transition: width .2s;
}
.upd-pct { font-size: 11.5px; color: var(--text2); }
.upd-actions { display: flex; gap: var(--sp-2); flex-shrink: 0; }
.upd-btn {
  padding: 7px 14px; border: none; border-radius: 999px; cursor: pointer;
  font-size: 12.5px; font-weight: var(--fw-semi);
  background: linear-gradient(135deg, var(--brand-1), var(--brand-2));
  color: #fff; white-space: nowrap;
}
.upd-btn.ghost {
  background: transparent; color: var(--text2); border: 1px solid var(--border);
}
.upd-btn:hover { opacity: .88; }

.upd-fade-enter-active, .upd-fade-leave-active { transition: opacity .3s, transform .3s; }
.upd-fade-enter-from, .upd-fade-leave-to { opacity: 0; transform: translateY(12px); }
</style>
