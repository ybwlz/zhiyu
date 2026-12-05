<!-- 编辑资料（表单页）：头像 / 昵称 / 简介 / 个人信息（性别·生日·地区）/ 兴趣标签 -->
<template>
  <div class="ep-page">
    <div class="ep-head">
      <button class="ep-back" type="button" @click="$router.back()" aria-label="返回">←</button>
      <h1 class="ep-title">编辑资料</h1>
    </div>

    <div v-if="loading" class="center">加载中…</div>
    <form v-else @submit.prevent="save">
      <!-- 头像 -->
      <section class="ep-sec">
        <h2 class="ep-h2">头像</h2>
        <div class="ep-avatar-row">
          <span class="ep-avatar"><img v-if="avatarPreview" :src="avatarPreview" alt="" /><span v-else>{{ (form.nickname || '?').slice(0, 1) }}</span></span>
          <div class="ep-avatar-side">
            <label class="ep-btn">
              更换头像
              <input type="file" accept="image/*" hidden @change="onAvatarChange" />
            </label>
            <p class="ep-hint">头像会显示在主页、评论与消息里；支持 JPG / PNG / WebP，不超过 2MB</p>
          </div>
        </div>
      </section>

      <!-- 昵称 / 简介 -->
      <section class="ep-sec">
        <h2 class="ep-h2">名字与简介</h2>
        <label class="ep-field">
          <span class="ep-label">昵称 <i class="ep-req">*</i></span>
          <input v-model="form.nickname" maxlength="32" placeholder="给自己起个名字" />
          <span class="ep-hint">展示在主页、评论与消息里，2–32 个字符</span>
        </label>
        <label class="ep-field">
          <span class="ep-label">简介</span>
          <textarea v-model="form.bio" maxlength="200" rows="3" placeholder="一句话介绍自己，比如：在读什么、喜欢什么"></textarea>
          <span class="ep-hint-row"><span class="ep-hint">会显示在你的主页头区</span><span class="ep-count">{{ (form.bio || '').length }}/200</span></span>
        </label>
        <div class="ep-id-row"><span class="ep-label">我的 ID</span><span class="ep-id">{{ username }}（不可修改）</span></div>
      </section>

      <!-- 个人信息 -->
      <section class="ep-sec">
        <h2 class="ep-h2">个人信息</h2>
        <div class="ep-field">
          <span class="ep-label">性别</span>
          <div class="ep-seg" role="radiogroup" aria-label="性别">
            <button v-for="g in ['男', '女', '保密']" :key="g" type="button" :class="{ on: form.gender === g }" @click="form.gender = g">{{ g }}</button>
          </div>
          <span class="ep-hint">仅自己可见，不会展示在主页上</span>
        </div>
        <label class="ep-field">
          <span class="ep-label">生日</span>
          <input v-model="form.birthday" type="date" />
          <span class="ep-hint">仅自己可见；生日当天会收到一句祝福</span>
        </label>
        <label class="ep-field">
          <span class="ep-label">地区</span>
          <input v-model="form.region" maxlength="64" placeholder="如：贵州 · 贵阳" />
          <span class="ep-hint">仅自己可见</span>
        </label>
      </section>

      <!-- 兴趣标签 -->
      <section class="ep-sec">
        <h2 class="ep-h2">兴趣标签</h2>
        <label class="ep-field">
          <span class="ep-label">兴趣</span>
          <input v-model="form.interests" maxlength="200" placeholder="用逗号分隔，如：数学，摄影，羽毛球" />
          <span class="ep-hint">展示在主页简介下方，方便找到同好</span>
        </label>
        <div class="ep-chips">
          <button v-for="t in SUGGESTIONS" :key="t" type="button" class="ep-chip" @click="addInterest(t)">+ {{ t }}</button>
        </div>
      </section>

      <div class="ep-actions">
        <button type="button" class="ep-cancel" @click="$router.back()">取消</button>
        <button type="submit" class="ep-save" :disabled="saving">{{ saving ? '保存中…' : '保存' }}</button>
      </div>
    </form>

    <AvatarCrop :visible="cropVisible" :file="cropFile" @done="onCropDone" @close="cropVisible = false" />
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import api from '@/utils/api.js'
import { useAuthStore } from '@/stores/auth.js'
import AvatarCrop from '@/components/AvatarCrop.vue'

const router = useRouter()
const auth = useAuthStore()

const loading = ref(true)
const saving = ref(false)
const username = ref('')
const avatarPreview = ref('')
const cropVisible = ref(false)
const cropFile = ref(null)
const form = ref({ nickname: '', bio: '', gender: '保密', birthday: '', region: '', interests: '' })
const SUGGESTIONS = ['数学', '阅读', '写作', '摄影', '音乐', '运动', '编程', '旅行']

const load = async () => {
  if (!auth.isLogin || !auth.user?.id) { router.push('/login'); return }
  try {
    const r = await api.get('/users/' + auth.user.id)
    const d = r.data
    username.value = d.username || ''
    avatarPreview.value = d.avatar || ''
    form.value = {
      nickname: d.nickname || '',
      bio: d.bio || '',
      gender: ['男', '女', '保密'].includes(d.gender) ? d.gender : '保密',
      birthday: d.birthday || '',
      region: d.region || '',
      interests: d.interests || '',
    }
  } catch (e) { ElMessage.error('加载失败') }
  loading.value = false
}

const onAvatarChange = (e) => {
  const file = e.target.files && e.target.files[0]
  if (!file) return
  cropFile.value = file
  cropVisible.value = true
  e.target.value = ''
}
const onCropDone = async (file) => {
  cropVisible.value = false
  try {
    const res = await auth.uploadAvatar(file)
    avatarPreview.value = res.avatar
    ElMessage.success('头像已更新')
  } catch (err) { ElMessage.error(err.response?.data?.error || '上传失败') }
}

const addInterest = (t) => {
  const parts = (form.value.interests || '').split(/[,，、]/).map((s) => s.trim()).filter(Boolean)
  if (!parts.includes(t)) parts.push(t)
  form.value.interests = parts.join('，')
}

const save = async () => {
  const nickname = (form.value.nickname || '').trim()
  if (!nickname) { ElMessage.warning('昵称不能为空'); return }
  saving.value = true
  try {
    await auth.updateProfile({
      nickname,
      bio: (form.value.bio || '').trim(),
      gender: form.value.gender,
      birthday: form.value.birthday || '',
      region: (form.value.region || '').trim(),
      interests: (form.value.interests || '').trim(),
    })
    ElMessage.success('资料已保存')
    router.back()
  } catch (e) { ElMessage.error('保存失败，请重试') }
  saving.value = false
}

onMounted(load)
</script>

<style scoped>
.ep-page { max-width: var(--content-narrow); margin: 0 auto; padding: var(--page-pad-top) 18px 76px; box-sizing: border-box; }
.ep-head { display: flex; align-items: center; gap: 10px; margin-bottom: 18px; }
.ep-back { border: none; background: transparent; font-size: 18px; color: var(--text1); cursor: pointer; padding: 2px var(--sp-1); }
.ep-title { margin: 0; font-size: var(--title-sm); font-weight: 800; color: var(--text1); }
.center { text-align: center; color: var(--text2); padding: 80px 0; }
.ep-sec {
  background: var(--card-bg); border: 1px solid var(--border);
  border-radius: 18px; padding: 18px 20px; margin-bottom: 14px;
}
.ep-h2 { margin: 0 0 14px; font-size: var(--fs-base); font-weight: 800; color: var(--text1); }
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
  background: transparent; color: var(--brand-1); font-size: var(--fs-md); font-weight: 600;
}
.ep-btn:hover { background: color-mix(in srgb, var(--brand-1) 10%, transparent); }
.ep-hint { font-size: var(--fs-sm); color: var(--text2); line-height: 1.6; margin: 0; }
.ep-field { display: flex; flex-direction: column; gap: 7px; margin-bottom: var(--sp-4); }
.ep-field:last-child { margin-bottom: 0; }
.ep-label { font-size: var(--fs-md); font-weight: 700; color: var(--text1); }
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
  font-size: var(--fs-md); font-weight: 700; color: var(--text2); cursor: pointer; white-space: nowrap;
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
  border: 1px solid var(--border); background: transparent; color: var(--text2); font-size: 14px; font-weight: 600;
}
.ep-save {
  flex: 2; padding: var(--sp-3); border-radius: 999px; cursor: pointer; border: none;
  background: var(--brand-1); color: #fff; font-size: 14px; font-weight: 700;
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
</style>
