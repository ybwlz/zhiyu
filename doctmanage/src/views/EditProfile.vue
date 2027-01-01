<!-- 编辑资料（表单页）：头像 / 昵称 / 简介 / 个人信息（性别·生日·地区）/ 兴趣标签 -->
<template>
  <div class="ep-page">
    <div class="ep-head">
      <button class="ep-back" type="button" @click="goBack" :aria-label="$t('返回')">←</button>
      <h1 class="ep-title">{{ $t('编辑资料') }}</h1>
    </div>

    <div v-if="loading" class="center">{{ $t('加载中…') }}</div>
    <div v-else-if="loadError" class="center">
      <p>{{ $t('你的资料没加载出来，先别改，免得把原来的覆盖掉。') }}</p>
      <button type="button" class="ep-btn" @click="load">{{ $t('重新加载') }}</button>
    </div>
    <form v-else @submit.prevent="save">
      <!-- 头像 -->
      <section class="ep-sec">
        <h2 class="ep-h2">{{ $t('头像') }}</h2>
        <div class="ep-avatar-row">
          <span class="ep-avatar"><img v-if="avatarPreview" :src="avatarPreview" alt="" /><span v-else-if="selectedAvatar && selectedAvatar.kind === 'preset'" class="ep-avatar-preset">{{ presetLabel(selectedAvatar) }}</span><span v-else>{{ (form.nickname || '?').slice(0, 1) }}</span></span>
          <div class="ep-avatar-side">
            <label class="ep-btn" :class="{ disabled: uploadingAvatar }">
              {{ uploadingAvatar ? $t('上传中…') : $t('更换头像') }}
              <input type="file" accept="image/*" hidden :disabled="uploadingAvatar" @change="onAvatarChange" />
            </label>
            <p class="ep-hint">{{ $t('头像会显示在主页、评论与消息里；支持 JPG / PNG / WebP，不超过 2MB。选好图裁剪完点「确定」才换上，取消不会动现在的头像。') }}</p>
          </div>
        </div>
        <div v-if="avatarHistory.length" class="ep-history">
          <p class="ep-hint">{{ $t('以前用过的头像，点一张先预览，点「完成换上」才真正换；删掉只是删历史，不动现在正在用的头像。') }}</p>
          <div class="ep-history-grid">
            <div v-for="h in avatarHistory" :key="h.kind + ':' + h.value" class="ep-history-item">
              <button type="button" class="ep-history-thumb" :class="{ on: selectedAvatar && selectedAvatar.kind === h.kind && selectedAvatar.value === h.value }"
                :aria-label="h.current ? $t('当前头像') : (h.kind === 'preset' ? presetLabel(h) : $t('预览这个历史头像'))" @click="selectHistory(h)">
                <img v-if="h.kind === 'url'" :src="h.value" alt="" />
                <span v-else class="ep-preset">{{ presetLabel(h) }}</span>
              </button>
              <span v-if="h.current" class="ep-history-tag">{{ $t('使用中') }}</span>
              <button v-if="confirmDelete !== h.kind + ':' + h.value" type="button" class="ep-history-del"
                :disabled="deletingHistory" @click="confirmDelete = h.kind + ':' + h.value">{{ $t('删除') }}</button>
              <span v-else class="ep-history-confirm">
                <button type="button" class="ep-history-del danger" :disabled="deletingHistory" @click="deleteHistory(h)">{{ deletingHistory ? $t('删除中…') : $t('只删历史') }}</button>
                <button type="button" class="ep-history-del" :disabled="deletingHistory" @click="confirmDelete = ''">{{ $t('取消') }}</button>
              </span>
            </div>
          </div>
          <div v-if="selectedAvatar && !selectedAvatar.current" class="ep-history-actions">
            <span class="ep-hint">{{ $t('上面大头像是预览，还没换上。') }}</span>
            <button type="button" class="ep-btn" :disabled="applyingAvatar" @click="cancelSelect">{{ $t('取消选择') }}</button>
            <button type="button" class="ep-btn primary" :disabled="applyingAvatar" @click="applyHistory">{{ applyingAvatar ? $t('换上中…') : $t('完成换上') }}</button>
          </div>
        </div>
      </section>

      <!-- 昵称 / 签名 / 简介 -->
      <section class="ep-sec">
        <h2 class="ep-h2">{{ $t('名字与简介') }}</h2>
        <label class="ep-field">
          <span class="ep-label">{{ $t('昵称') }} <i class="ep-req">*</i></span>
          <input v-model="form.nickname" maxlength="32" :aria-label="$t('给自己起个名字')" :placeholder="$t('给自己起个名字')" />
          <span class="ep-hint">{{ $t('展示在主页、评论与消息里，2–32 个字符') }}</span>
        </label>
        <label class="ep-field">
          <span class="ep-label">{{ $t('主页签名') }}</span>
          <input v-model="form.home_signature" maxlength="40" :aria-label="$t('显示在主页名字下面的一句话')" :placeholder="$t('显示在主页名字下面的一句话')" />
          <span class="ep-hint-row"><span class="ep-hint">{{ $t('主页签名胶囊里显示这句；留空就显示简介') }}</span><span class="ep-count">{{ (form.home_signature || '').length }}/40</span></span>
        </label>
        <label class="ep-field">
          <span class="ep-label">{{ $t('简介') }}</span>
          <textarea v-model="form.bio" maxlength="200" rows="3" :aria-label="$t('一句话介绍自己，比如：在读什么、喜欢什么')" :placeholder="$t('一句话介绍自己，比如：在读什么、喜欢什么')"></textarea>
          <span class="ep-hint-row"><span class="ep-hint">{{ $t('会显示在你的主页头区') }}</span><span class="ep-count">{{ (form.bio || '').length }}/200</span></span>
        </label>
        <div class="ep-id-row"><span class="ep-label">{{ $t('我的 ID') }}</span><span class="ep-id">@{{ username }}</span><router-link class="ep-id-link" to="/zhiyu/settings/account-id">{{ $t('修改 ID') }}</router-link><span class="ep-hint">{{ $t('每月可改一次') }}</span></div>
      </section>

      <!-- 个人信息 -->
      <section class="ep-sec">
        <h2 class="ep-h2">{{ $t('个人信息') }}</h2>
        <div class="ep-field">
          <span class="ep-label">{{ $t('性别') }}</span>
          <div class="ep-seg" role="radiogroup" :aria-label="$t('性别')">
            <button v-for="g in ['男', '女', '保密']" :key="g" type="button" role="radio" :aria-checked="form.gender === g" :class="{ on: form.gender === g }" @click="form.gender = g">{{ $t(g) }}</button>
          </div>
          <span class="ep-hint">{{ $t('仅自己可见，不会展示在主页上') }}</span>
        </div>
        <label class="ep-field">
          <span class="ep-label">{{ $t('生日') }}</span>
          <input v-model="form.birthday" type="date" :aria-label="$t('生日')" />
          <span class="ep-hint">{{ $t('仅自己可见；生日当天会收到一句祝福') }}</span>
        </label>
        <label class="ep-field">
          <span class="ep-label">{{ $t('地区') }}</span>
          <input v-model="form.region" maxlength="64" :aria-label="$t('如：贵州 · 贵阳')" :placeholder="$t('如：贵州 · 贵阳')" />
          <span class="ep-hint">{{ $t('仅自己可见') }}</span>
        </label>
      </section>

      <!-- 兴趣标签 -->
      <section class="ep-sec">
        <h2 class="ep-h2">{{ $t('兴趣标签') }}</h2>
        <label class="ep-field">
          <span class="ep-label">{{ $t('兴趣') }}</span>
          <input v-model="form.interests" maxlength="200" :aria-label="$t('用逗号分隔，如：数学，摄影，羽毛球')" :placeholder="$t('用逗号分隔，如：数学，摄影，羽毛球')" />
          <span class="ep-hint">{{ $t('展示在主页简介下方，方便找到同好') }}</span>
        </label>
        <div class="ep-chips">
          <button v-for="s in SUGGESTIONS" :key="s" type="button" class="ep-chip" @click="addInterest(s)">+ {{ $t(s) }}</button>
        </div>
      </section>

      <div class="ep-actions">
        <button type="button" class="ep-cancel" :disabled="saving" @click="goBack">{{ $t('取消') }}</button>
        <button type="submit" class="ep-save" :disabled="saving">{{ saving ? $t('保存中…') : $t('保存') }}</button>
      </div>
    </form>

    <AvatarCrop :visible="cropVisible" :file="cropFile" @done="onCropDone" @close="cropVisible = false" />
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onBeforeUnmount } from 'vue'
import { t as tr } from '@/i18n/index.js'
import toast from '@/utils/toast.js'
import { useRouter, onBeforeRouteLeave } from 'vue-router'
import { confirmDialog } from '@/utils/confirm.js'

import api from '@/utils/api.js'
import { useAuthStore } from '@/stores/auth.js'
import AvatarCrop from '@/components/AvatarCrop.vue'
import { validateNickname, validateBirthday, humanError } from '@/utils/profileEdit.js'

const router = useRouter()
const auth = useAuthStore()

const loading = ref(true)
const loadError = ref(false)
const saving = ref(false)
const username = ref('')
const avatarPreview = ref('')
const currentAvatar = ref('')
const avatarHistory = ref([])
const selectedAvatar = ref(null)
const confirmDelete = ref('')
const deletingHistory = ref(false)
const applyingAvatar = ref(false)
const uploadingAvatar = ref(false)
const cropVisible = ref(false)
const cropFile = ref(null)
const form = ref({ nickname: '', home_signature: '', bio: '', gender: '保密', birthday: '', region: '', interests: '' })
const savedForm = ref(null) // 加载/保存成功时的快照，脏检查基准
const isDirty = computed(() => {
  if (!savedForm.value) return false
  if (selectedAvatar.value && !selectedAvatar.value.current) return true
  return JSON.stringify(form.value) !== JSON.stringify(savedForm.value)
})
const presetLabel = (h) => tr('预置头像 {n}', { n: (parseInt(h?.value, 10) || 0) + 1 })
// 直达本页（刷新/粘贴链接）时 history 没有上一页，router.back() 无处可去：
// 有历史才 back，没有就回自己主页。保存成功同样走这里。
const leaveTo = () => {
  if (window.history.length > 1) router.back()
  else router.push(auth.user?.public_id ? '/zhiyu/user/' + auth.user.public_id : '/zhiyu/notes')
}
let leaveConfirmed = false
const goBack = async () => {
  if (isDirty.value && !leaveConfirmed) {
    try {
      await confirmDialog(tr('有没保存的改动，离开就丢了。确定离开吗？'), tr('未保存的改动'),
        { confirmButtonText: tr('离开'), cancelButtonText: tr('继续编辑'), type: 'warning' })
    } catch (e) { return }
    leaveConfirmed = true
  }
  leaveTo()
}
onBeforeRouteLeave(async () => {
  if (!isDirty.value || leaveConfirmed) return true
  try {
    await confirmDialog(tr('有没保存的改动，离开就丢了。确定离开吗？'), tr('未保存的改动'),
      { confirmButtonText: tr('离开'), cancelButtonText: tr('继续编辑'), type: 'warning' })
    leaveConfirmed = true
    return true
  } catch (e) { return false }
})
const onBeforeUnload = (e) => { if (isDirty.value && !leaveConfirmed) { e.preventDefault(); e.returnValue = '' } }
const SUGGESTIONS = ['数学', '阅读', '写作', '摄影', '音乐', '运动', '编程', '旅行']

const load = async () => {
  if (!auth.isLogin || !auth.user?.id) { router.push('/login'); return }
  loading.value = true
  loadError.value = false
  try {
    const r = await api.get('/users/' + auth.user.id)
    const d = r.data
    username.value = d.username || ''
    avatarPreview.value = d.avatar || ''
    currentAvatar.value = d.avatar || ''
    avatarHistory.value = Array.isArray(d.avatar_history) ? d.avatar_history : []
    selectedAvatar.value = null
    form.value = {
      nickname: d.nickname || '',
      home_signature: d.home_signature || '',
      bio: d.bio || '',
      gender: ['男', '女', '保密'].includes(d.gender) ? d.gender : '保密',
      birthday: d.birthday || '',
      region: d.region || '',
      interests: d.interests || '',
    }
    savedForm.value = { ...form.value }
  } catch (e) {
    // 加载失败不摆空表单：填了保存会把原来的资料覆盖成空的
    loadError.value = true
    toast.error(tr('资料加载失败'))
  }
  loading.value = false
}

const refreshHistory = async () => {
  try {
    const r = await api.get('/user/avatars')
    avatarHistory.value = Array.isArray(r.data.avatars) ? r.data.avatars : avatarHistory.value
  } catch (e) { /* 历史刷新失败留旧列表，不装空 */ }
}

const onAvatarChange = (e) => {
  const file = e.target.files && e.target.files[0]
  e.target.value = ''
  if (!file || uploadingAvatar.value) return
  if (!file.type.startsWith('image/')) { toast.warning(tr('选的不是图片，换一张试试')); return }
  cropFile.value = file
  cropVisible.value = true
}
const onCropDone = async (file) => {
  cropVisible.value = false
  if (uploadingAvatar.value) return
  uploadingAvatar.value = true
  try {
    const res = await auth.uploadAvatar(file)
    avatarPreview.value = res.avatar
    currentAvatar.value = res.avatar
    selectedAvatar.value = null
    toast.success(tr('头像已更新'))
    refreshHistory()
  } catch (err) {
    toast.error(humanError(err, tr('头像没上传上，现在的头像没变，稍后重试')))
  } finally { uploadingAvatar.value = false }
}

// 点历史头像只预览（大头像跟着变），点「完成换上」才真正换
const selectHistory = (h) => {
  selectedAvatar.value = h
  avatarPreview.value = h.kind === 'url' ? h.value : ''
}
const cancelSelect = () => {
  selectedAvatar.value = null
  avatarPreview.value = currentAvatar.value
}
const applyHistory = async () => {
  const h = selectedAvatar.value
  if (!h || applyingAvatar.value) return
  applyingAvatar.value = true
  try {
    const r = await api.post('/user/avatar/apply', { kind: h.kind, value: h.value })
    currentAvatar.value = r.data.avatar || ''
    avatarPreview.value = currentAvatar.value
    if (auth.user) { auth.user.avatar = currentAvatar.value || null; localStorage.setItem('kb_user', JSON.stringify(auth.user)) }
    selectedAvatar.value = null
    toast.success(tr('头像已换上'))
    refreshHistory()
  } catch (err) {
    toast.error(humanError(err, tr('头像没换上，现在的头像没变，稍后重试')))
    avatarPreview.value = currentAvatar.value
    selectedAvatar.value = null
  } finally { applyingAvatar.value = false }
}
// 删历史只删历史记录：删的正好是当前头像，当前头像照常生效
const deleteHistory = async (h) => {
  if (deletingHistory.value) return
  deletingHistory.value = true
  try {
    await api.delete('/user/avatar/history', { data: { kind: h.kind, value: h.value } })
    avatarHistory.value = avatarHistory.value.filter((x) => !(x.kind === h.kind && x.value === h.value))
    if (selectedAvatar.value && selectedAvatar.value.kind === h.kind && selectedAvatar.value.value === h.value) cancelSelect()
    confirmDelete.value = ''
    toast.success(h.current ? tr('历史记录已删，现在的头像不受影响') : tr('历史头像已删除'))
  } catch (err) {
    toast.error(humanError(err, tr('没删掉，历史头像还在，稍后重试')))
  } finally { deletingHistory.value = false }
}

const addInterest = (tag) => {
  const parts = (form.value.interests || '').split(/[,，、]/).map((s) => s.trim()).filter(Boolean)
  if (parts.includes(tag)) return
  const next = [...parts, tag].join('，')
  if (next.length > 200) { toast.warning(tr('兴趣最多 200 个字，先删掉几个再加')); return }
  form.value.interests = next
}

const save = async () => {
  if (saving.value) return
  const nickname = (form.value.nickname || '').trim()
  const nickErr = validateNickname(nickname)
  if (nickErr) { toast.warning(nickErr); return }
  const birthErr = validateBirthday(form.value.birthday)
  if (birthErr) { toast.warning(birthErr); return }
  saving.value = true
  try {
    await auth.updateProfile({
      nickname,
      home_signature: (form.value.home_signature || '').trim(),
      bio: (form.value.bio || '').trim(),
      gender: form.value.gender,
      birthday: form.value.birthday || '',
      region: (form.value.region || '').trim(),
      interests: (form.value.interests || '').trim(),
    })
    toast.success(tr('资料已保存'))
    savedForm.value = { ...form.value }
    leaveConfirmed = true
    leaveTo()
  } catch (e) {
    // 保存失败留在这页、输入都在，只说清原因
    toast.error(humanError(e, tr('资料没保存上，你填的还在这一页，稍后重试')))
  } finally { saving.value = false }
}

onMounted(() => { load(); window.addEventListener('beforeunload', onBeforeUnload) })
onBeforeUnmount(() => window.removeEventListener('beforeunload', onBeforeUnload))
</script>

<style scoped>
.ep-page { max-width: var(--content-narrow); margin: 0 auto; padding: var(--page-pad-top) 18px 40px; box-sizing: border-box; }
.ep-head { display: flex; align-items: center; gap: 10px; margin-bottom: 14px; }
.ep-back { border: none; background: transparent; font-size: 18px; color: var(--text1); cursor: pointer; padding: 2px var(--sp-1); }
.ep-title { margin: 0; font-size: 17px; font-weight: var(--fw-xbold); color: var(--text1); }
.center { text-align: center; color: var(--text2); padding: 28px 0; }
.ep-sec {
  background: var(--card-bg); border: 1px solid var(--border);
  border-radius: 18px; padding: 18px 20px; margin-bottom: 14px;
}
.ep-h2 { margin: 0 0 14px; font-size: var(--fs-base); font-weight: var(--fw-xbold); color: var(--text1); }
.ep-avatar-row { display: flex; align-items: center; gap: var(--sp-4); }
.ep-avatar {
  width: 72px; height: 72px; border-radius: 50%; flex-shrink: 0;
  background: linear-gradient(135deg, var(--brand-1), var(--brand-2));
  color: #fff; font-size: 28px;
  display: flex; align-items: center; justify-content: center; overflow: hidden;
}
.ep-avatar img { width: 100%; height: 100%; object-fit: cover; }
.ep-avatar-side { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: var(--sp-2); align-items: flex-start; }
.ep-btn {
  display: inline-flex; align-items: center; padding: var(--sp-2) 18px; border-radius: 999px; cursor: pointer;
  border: 1px solid color-mix(in srgb, var(--brand-1) 55%, transparent);
  background: transparent; color: var(--brand-1); font-size: var(--fs-md); font-weight: var(--fw-semi);
}
.ep-btn:hover { background: color-mix(in srgb, var(--brand-1) 10%, transparent); }
.ep-hint { font-size: var(--fs-sm); color: var(--text2); line-height: 1.6; margin: 0; }
.ep-field { display: flex; flex-direction: column; gap: 7px; margin-bottom: var(--sp-4); }
.ep-field:last-child { margin-bottom: 0; }
.ep-label { font-size: var(--fs-md); font-weight: var(--fw-bold); color: var(--text1); }
.ep-req { color: #b4442c; font-style: normal; }
.ep-field input, .ep-field textarea {
  padding: 11px 14px; border-radius: var(--r-md); border: 1px solid var(--border);
  background: var(--bg-soft); color: var(--text1); font-size: 14px; outline: none; resize: none; font-family: inherit;
  transition: border-color .18s;
}
.ep-field input:focus, .ep-field textarea:focus { border-color: color-mix(in srgb, var(--brand-1) 55%, transparent); }
.ep-field input::placeholder, .ep-field textarea::placeholder { color: var(--text2); }
.ep-hint-row { display: flex; justify-content: space-between; align-items: baseline; }
.ep-count { font-size: 11.5px; color: var(--text2); font-variant-numeric: tabular-nums; }
.ep-id-row { display: flex; align-items: baseline; gap: var(--sp-3); padding-top: 2px; }
.ep-id { font-size: 13.5px; color: var(--text2); }
.ep-seg { display: inline-flex; border: 1px solid var(--border); border-radius: 999px; overflow: hidden; background: var(--bg-soft); align-self: flex-start; }
.ep-seg button {
  border: none; background: transparent; padding: var(--sp-2) 20px;
  font-size: var(--fs-md); font-weight: var(--fw-bold); color: var(--text2); cursor: pointer; white-space: nowrap;
}
.ep-seg button.on { background: var(--brand-1); color: #fff; }
.ep-chips { display: flex; flex-wrap: wrap; gap: var(--sp-2); margin-top: var(--sp-1); }
.ep-chip {
  padding: 6px 14px; border-radius: 999px; cursor: pointer;
  border: 1px solid var(--border); background: var(--btn-bg);
  color: var(--text2); font-size: 12.5px;
}
.ep-chip:hover { color: var(--brand-1); border-color: color-mix(in srgb, var(--brand-1) 50%, transparent); }
.ep-actions { display: flex; gap: 10px; margin-top: 6px; }
.ep-cancel {
  flex: 1; padding: var(--sp-3); border-radius: 999px; cursor: pointer;
  border: 1px solid var(--border); background: transparent; color: var(--text2); font-size: 14px; font-weight: var(--fw-semi);
}
.ep-save {
  flex: 2; padding: var(--sp-3); border-radius: 999px; cursor: pointer; border: none;
  background: var(--brand-1); color: #fff; font-size: 14px; font-weight: var(--fw-bold);
}
.ep-save:disabled { opacity: .6; cursor: default; }
.ep-save:not(:disabled):hover { background: var(--brand-2); }
@media (max-width: 480px) {
  .ep-page { padding-left: 14px; padding-right: 14px; }
  .ep-sec { padding: var(--sp-4); }
}
@media (hover: none) and (pointer: coarse) {
  .ep-back, .ep-btn, .ep-seg button, .ep-chip, .ep-cancel, .ep-save { min-height: 44px; }
  .ep-back { min-width: 44px; }
}

.ep-btn.disabled { opacity: .55; pointer-events: none; }
.ep-btn.primary { background: var(--brand-1); color: #fff; border-color: transparent; }
.ep-btn:disabled { opacity: .55; cursor: default; }
.ep-id-link { font-size: 13.5px; color: var(--brand-1); font-weight: var(--fw-semi); text-decoration: none; white-space: nowrap; }
.ep-history { margin-top: 16px; border-top: 1px solid var(--border); padding-top: 14px; }
.ep-history-grid { display: flex; flex-wrap: wrap; gap: 14px; margin-top: 10px; }
.ep-history-item { display: flex; flex-direction: column; align-items: center; gap: 4px; width: 64px; }
.ep-history-thumb {
  width: 56px; height: 56px; border-radius: 50%; overflow: hidden; cursor: pointer; padding: 0;
  border: 2px solid var(--border); background: var(--bg-soft); color: var(--text2);
  display: flex; align-items: center; justify-content: center;
}
.ep-history-thumb.on { border-color: var(--brand-1); box-shadow: 0 0 0 2px color-mix(in srgb, var(--brand-1) 35%, transparent); }
.ep-history-thumb img { width: 100%; height: 100%; object-fit: cover; }
.ep-preset { font-size: 12px; }
.ep-avatar-preset { font-size: 15px; font-weight: var(--fw-bold); }
.ep-history-tag { font-size: 11.5px; color: var(--brand-1); font-weight: var(--fw-bold); }
.ep-history-del { border: none; background: transparent; color: var(--text2); font-size: 12px; cursor: pointer; padding: 2px 4px; }
.ep-history-del.danger { color: #b4442c; font-weight: var(--fw-bold); }
.ep-history-confirm { display: flex; gap: 2px; }
.ep-history-actions { display: flex; align-items: center; justify-content: flex-end; gap: 10px; flex-wrap: wrap; margin-top: 12px; }
.ep-history-actions .ep-hint { flex: 1 1 100%; }
.center p { margin: 0 0 14px; }
</style>
