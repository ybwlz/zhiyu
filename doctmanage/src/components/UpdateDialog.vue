<!-- 应用内更新弹窗（牛客式）：检测到新版本时弹出，点「立即更新」去下载新安装包，
     不用再手动找安装包。version.json 由服务端 /downloads/version.json 提供，取不到就静默不打扰。 -->
<template>
  <div class="upd-mask" @click.self="$emit('close')">
    <div class="upd-card">
      <div class="upd-hero"><span class="upd-seal">屿</span></div>
      <h3 class="upd-title">新版本更新提示</h3>
      <p class="upd-sub">知屿在手，学习不愁！</p>
      <div class="upd-notes">
        <p class="upd-ver">新版本 v{{ info.version }}（当前 v{{ current }})</p>
        <p v-for="(n, i) in info.notes" :key="i" class="upd-note">{{ i + 1 }}. {{ n }}</p>
      </div>
      <div class="upd-actions">
        <button class="upd-btn ghost" @click="$emit('close')">取消</button>
        <button class="upd-btn primary" @click="goUpdate">立即更新</button>
      </div>
    </div>
  </div>
</template>

<script setup>
const props = defineProps({
  info: { type: Object, required: true },
  current: { type: String, required: true },
})
defineEmits(['close'])

function goUpdate() {
  const url = props.info.apk_url || props.info.url || ''
  if (url) window.open(url, '_blank')
}
</script>

<style scoped>
.upd-mask {
  position: fixed; inset: 0; z-index: 400;
  background: rgba(0, 0, 0, .45);
  display: flex; align-items: center; justify-content: center;
  padding: 20px;
}
.upd-card {
  width: 340px; max-width: 92vw;
  background: var(--bg-soft);
  border: 1px solid var(--border);
  border-top: 3px solid var(--brand-1);
  border-radius: 18px;
  padding: 0 24px 22px;
  box-shadow: 0 24px 60px rgba(0, 0, 0, .3);
  text-align: center;
}
.upd-hero {
  display: flex; justify-content: center;
  margin-top: -26px; margin-bottom: 10px;
}
.upd-seal {
  width: 52px; height: 52px; border-radius: 14px;
  background: #b4442c; color: #fff;
  font-family: var(--font-display); font-size: 26px; font-weight: 700;
  display: flex; align-items: center; justify-content: center;
  box-shadow: 0 8px 20px rgba(180, 68, 44, .4);
}
.upd-title { margin: 0 0 4px; font-family: var(--font-display); font-size: 19px; font-weight: 700; color: var(--text1); }
.upd-sub { margin: 0 0 14px; font-size: 13px; color: var(--text2); }
.upd-notes { text-align: left; margin-bottom: 18px; }
.upd-ver { margin: 0 0 6px; font-size: 13px; font-weight: 700; color: var(--brand-1); }
.upd-note { margin: 0 0 4px; font-size: 13px; color: var(--text1); line-height: 1.6; }
.upd-actions { display: flex; gap: 12px; }
.upd-btn {
  flex: 1; padding: 11px 0; border-radius: 999px; cursor: pointer;
  font-size: 14px; font-weight: 700;
}
.upd-btn.ghost { border: 1px solid var(--border); background: var(--btn-bg); color: var(--text1); }
.upd-btn.primary { border: none; background: var(--brand-1); color: #fff; }
</style>
