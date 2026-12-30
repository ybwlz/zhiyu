<!-- 应用内更新弹窗（原生对话框样式）：检测到新版本时弹出，点「立即更新」去下载新安装包，
     不用再手动找安装包。version.json 由服务端 /downloads/version.json 提供，取不到就静默不打扰。
     样式按安卓原生对话框（Material 3）画：无装饰、无插画、无填充按钮，标题左对齐，
     操作是右对齐的文字按钮，不再是网页卡片式弹窗。 -->
<template>
  <div class="upd-mask" @click.self="$emit('close')">
    <div class="upd-card" role="dialog" aria-modal="true" :aria-label="$t('发现新版本')" v-trap="() => $emit('close')">
      <button class="upd-x" @click="$emit('close')" :aria-label="$t('关闭')">×</button>
      <h3 class="upd-title">{{ $t('发现新版本') }}</h3>
      <div class="upd-body">
        <p class="upd-ver">{{ $t('v{version}（当前 v{current}）', { version: info.version, current }) }}</p>
        <!-- 只显示最新一条更新说明：version.json 的 notes 是全量历史（几十条），
             全塞进来弹窗会比屏幕还高、取消按钮点不到。完整历史去 /changelog 看。 -->
        <p v-if="info.notes && info.notes.length" class="upd-note">{{ $t(info.notes[0]) }}</p>
        <router-link v-if="info.notes && info.notes.length > 1" class="upd-more" to="/changelog" @click="$emit('close')">{{ $t('查看完整更新日志（共 {n} 条）', { n: info.notes.length }) }}</router-link>
      </div>
      <div class="upd-actions">
        <button class="upd-btn" @click="$emit('close')">{{ $t('取消') }}</button>
        <button class="upd-btn primary" @click="goUpdate">{{ $t('立即更新') }}</button>
      </div>
    </div>
  </div>
</template>

<script setup>
import { openExternal } from '@/utils/openExternal.js'

const props = defineProps({
  info: { type: Object, required: true },
  current: { type: String, required: true },
})
defineEmits(['close'])

function goUpdate() {
  const url = props.info.apk_url || props.info.url || ''
  // 桌面端走系统浏览器（window.open 在 WebView2 里静默失败）
  if (url) openExternal(url)
}
</script>

<style scoped>
.upd-mask {
  position: fixed; inset: 0; z-index: 400;
  background: rgba(0, 0, 0, .32);
  display: flex; align-items: center; justify-content: center;
  padding: var(--sp-6);
}
.upd-card {
  position: relative;
  width: 320px; max-width: 92vw;
  max-height: 82vh;
  display: flex; flex-direction: column;
  background: var(--bg-soft);
  border: none;
  border-radius: var(--r-panel);
  padding: 20px 20px var(--sp-4);
  box-shadow: 0 8px 24px rgba(0, 0, 0, .18), 0 2px 8px rgba(0, 0, 0, .12);
  text-align: left;
}
.upd-x {
  position: absolute; top: 12px; right: 16px;
  border: none; background: none; cursor: pointer;
  font-size: 22px; line-height: 1; color: var(--text2); padding: var(--sp-1); min-width: 40px; min-height: 40px;
}
.upd-title { margin: 0 0 var(--sp-3); font-family: var(--font-display); font-size: 18px; font-weight: var(--fw-bold); color: var(--text1); }
.upd-body { margin-bottom: var(--sp-4); overflow-y: auto; min-height: 0; }
.upd-ver { margin: 0 0 var(--sp-2); font-size: 14px; font-weight: var(--fw-semi); color: var(--text1); }
.upd-note { margin: 0 0 var(--sp-1); font-size: 14px; color: var(--text1); line-height: 1.6; }
.upd-more { display: inline-block; margin-top: var(--sp-2); font-size: 13px; color: var(--brand-1); }
.upd-actions { display: flex; justify-content: flex-end; gap: var(--sp-2); flex-shrink: 0; }
.upd-btn {
  min-height: 40px; box-sizing: border-box;
  padding: 10px var(--sp-3); border: none; border-radius: var(--r-sm); cursor: pointer;
  background: none; font-size: 14px; font-weight: var(--fw-semi); color: var(--text2);
}
.upd-btn.primary { color: var(--brand-1); }
</style>
