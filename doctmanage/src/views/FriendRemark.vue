<!-- 好友备注整页（2026-12-29）：填东西用页面不用弹窗。
     备注单向私有：只在我的好友列表里显示，对方看不到。 -->
<template>
  <div class="remark-page">
    <button type="button" class="back-btn" @click="goBack">{{ $t('‹ 返回好友') }}</button>
    <h2 class="page-title">{{ $t('好友备注') }}</h2>

    <div v-if="loading" class="r-state">{{ $t('加载中…') }}</div>
    <div v-else-if="loadError" class="r-state">
      <p>{{ loadError }}</p>
      <button type="button" class="save-btn" @click="load">{{ $t('重新加载') }}</button>
    </div>
    <template v-else>
      <div class="r-who">
        <span class="r-avatar"><img loading="lazy" decoding="async" v-if="friend.avatar && !avatarBroken" :src="friend.avatar" alt="" @error="avatarBroken = true" /><span v-else>{{ (friend.nickname || friend.username || '?').slice(0, 1) }}</span></span>
        <div class="r-who-info">
          <div class="r-name">{{ friend.nickname || friend.username }}</div>
          <div class="r-id">@{{ friend.username }}</div>
        </div>
      </div>

      <label class="r-label" for="remark-input">{{ $t('备注名') }}</label>
      <input id="remark-input" v-model="remark" class="r-input" maxlength="30"
        :placeholder="$t('给他起个只有你看得到的名字')" @keyup.enter="save" />
      <p class="r-hint">{{ $t('最多 30 个字（已输入 {a} / 30），只在你的好友列表和关注动态里显示，对方看不到。清空保存即去掉备注。', { a: remark.length }) }}</p>
      <p v-if="saveError" class="r-error">{{ saveError }}</p>

      <div class="r-actions">
        <button type="button" class="save-btn" :disabled="saving || !changed" @click="save">
          {{saving ? $t('保存中…') : $t('保存备注')}}
        </button>
        <button v-if="friend.remark" type="button" class="clear-btn" :disabled="saving" @click="clearRemark">{{ $t('去掉备注') }}</button>
      </div>
    </template>
  </div>
</template>

<script setup>
import { t as tr } from '@/i18n/index.js'
import { ref, computed, onMounted, watch } from 'vue'
import { useRoute, useRouter, onBeforeRouteLeave } from 'vue-router'
import api from '@/utils/api.js'
import toast from '@/utils/toast.js'
import { confirmDialog } from '@/utils/confirm.js'

const route = useRoute()
const router = useRouter()
const loading = ref(true)
const loadError = ref('')
const friend = ref(null)
const remark = ref('')
const saving = ref(false)
const saveError = ref('')
const avatarBroken = ref(false)
const changed = computed(() => remark.value.trim() !== (friend.value?.remark || ''))

let leaveConfirmed = false // 页内返回已确认过，路由守卫不许再问第二遍
const goBack = async () => {
  // 改了没存就返回，先问一句，不悄悄丢掉输入
  if (changed.value) {
    try {
      await confirmDialog(tr('备注还没保存，确定离开吗？'), tr('未保存'), { confirmButtonText: tr('离开'), cancelButtonText: tr('继续编辑'), type: 'warning' })
    } catch (e) { return }
  }
  leaveConfirmed = true
  router.push('/zhiyu/friends?tab=friends')
}

const load = async () => {
  loading.value = true
  loadError.value = ''
  try {
    const res = await api.get('/friends')
    const row = (res.data.list || []).find((x) => String(x.id) === String(route.params.rid))
    if (!row || row.status !== 'accepted') {
      loadError.value = tr('这位好友不在你的好友列表里了')
      return
    }
    friend.value = row
    remark.value = row.remark || ''
  } catch (e) {
    loadError.value = tr('没加载出来，可能是网络问题')
  } finally {
    loading.value = false
  }
}

const save = async () => {
  if (saving.value || !changed.value) return
  saving.value = true
  saveError.value = ''
  const sent = remark.value.trim() // 快照发送值：保存途中继续编辑不被静默吞
  try {
    await api.put('/friends/' + friend.value.id + '/remark', { remark: sent })
    friend.value.remark = sent // 已存：返回时不再误报未保存
    toast.success(sent ? tr('备注已保存') : tr('备注已去掉'))
    goBack()
  } catch (e) {
    // 失败留页明说可重试，不假装存上了
    saveError.value = tr('{a}，请重试', { a: e.response?.data?.error || tr('没保存成功') })
  } finally {
    saving.value = false
  }
}

const clearRemark = () => { remark.value = ''; save() }

// 浏览器返回/点侧栏切页也拦未保存，不只页内返回按钮（保存成功后 changed 已清，不误拦）
onBeforeRouteLeave(async () => {
  if (!changed.value || leaveConfirmed) return true
  try {
    await confirmDialog(tr('备注还没保存，确定离开吗？'), tr('未保存'), { confirmButtonText: tr('离开'), cancelButtonText: tr('继续编辑'), type: 'warning' })
    return true
  } catch (e) { return false }
})

onMounted(load)
// 同页改 rid（深链/改 URL）：组件被复用不重跑 onMounted，
// 不重载的话界面是 A、保存却写给 B
watch(() => route.params.rid, (rid, prev) => {
  if (rid && prev && String(rid) !== String(prev)) {
    friend.value = null
    remark.value = ''
    load()
  }
})
</script>

<style scoped>
.remark-page { max-width: var(--content-narrow); margin: 0 auto; padding: var(--page-pad-top) 18px 40px; }
.back-btn { border: none; background: none; padding: 6px 2px; min-height: 40px; cursor: pointer; color: var(--brand-1); font-size: 14px; font-weight: var(--fw-semi); }
.page-title { font-size: 17px; font-weight: var(--fw-xbold); color: var(--text1); margin: 6px 0 14px; }
.r-state { text-align: center; padding: 28px 0; color: var(--text2); font-size: 14px; }
.r-state p { margin: 0 0 14px; }
.r-who { display: flex; align-items: center; gap: 14px; padding: var(--sp-3) 14px; background: var(--card-bg); border: 1px solid var(--border); border-radius: 14px; margin-bottom: 16px; }
.r-avatar { width: 44px; height: 44px; border-radius: 50%; flex-shrink: 0; background: linear-gradient(135deg, var(--brand-1), var(--brand-2)); color: #fff; font-size: 17px; display: flex; align-items: center; justify-content: center; overflow: hidden; }
.r-avatar img { width: 100%; height: 100%; object-fit: cover; }
.r-who-info { flex: 1; min-width: 0; }
.r-name { font-size: 15px; font-weight: var(--fw-bold); color: var(--text1); overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.r-id { font-size: var(--fs-sm); color: var(--text2); margin-top: 3px; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.r-label { display: block; font-size: 13.5px; font-weight: var(--fw-bold); color: var(--text1); margin-bottom: 8px; }
.r-input { width: 100%; max-width: 480px; box-sizing: border-box; padding: 11px var(--sp-4); border-radius: var(--r-md); border: 1px solid var(--border); background: var(--btn-bg); color: var(--text1); font-size: 14px; outline: none; }
.r-input:focus { border-color: color-mix(in srgb, var(--brand-1) 55%, transparent); }
.r-hint { margin: 10px 0 0; font-size: 12.5px; color: var(--text2); }
.r-error { margin: 12px 0 0; font-size: 13px; color: var(--danger, #e5484d); }
.r-actions { display: flex; gap: 10px; margin-top: 18px; flex-wrap: wrap; }
.save-btn { min-height: 40px; padding: 10px 28px; border-radius: 999px; cursor: pointer; border: none; background: linear-gradient(135deg, var(--brand-1), var(--brand-2)); color: #fff; font-size: 13.5px; font-weight: var(--fw-semi); }
.save-btn:disabled { opacity: .55; cursor: default; }
.clear-btn { min-height: 40px; padding: 10px 22px; border-radius: 999px; cursor: pointer; border: 1px solid var(--border); background: var(--btn-bg); color: var(--text2); font-size: 13.5px; font-weight: var(--fw-semi); }
.clear-btn:disabled { opacity: .55; cursor: default; }
@media (hover: none) and (pointer: coarse) {
  .save-btn, .clear-btn, .back-btn { min-height: 44px; }
}
</style>
