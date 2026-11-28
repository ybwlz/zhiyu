<!-- 官网 · 联系我们（独立页，对标开放平台 contact：说明 + 表单 + 邮箱） -->
<template>
  <div class="site-page contact-page">
    <div class="page-header">
      <p class="kicker">CONTACT</p>
      <h1 class="title">联系<span class="grad">我们</span></h1>
      <p class="desc">
        如果您有任何有关产品使用、功能建议、Bug 反馈或合作意向，请填写以下表单，或直接发送邮件至
        <a class="mail" :href="'mailto:' + email">{{ email }}</a>。我们会尽快和您取得联系。
      </p>
    </div>

    <form class="contact-form" @submit.prevent="submit">
      <label class="field">
        <span class="label">我们有什么可以帮您 <em>*</em></span>
        <select v-model="form.topic" required>
          <option value="" disabled>请选择</option>
          <option v-for="t in topics" :key="t" :value="t">{{ t }}</option>
        </select>
      </label>

      <label class="field">
        <span class="label">您的邮箱 <em>*</em></span>
        <input v-model.trim="form.email" type="email" required placeholder="方便我们回复您" />
      </label>

      <label class="field">
        <span class="label">问题或建议描述 <em>*</em></span>
        <textarea v-model.trim="form.message" rows="6" required placeholder="请尽量描述清楚使用场景、版本与复现步骤"></textarea>
      </label>

      <div class="form-foot">
        <p class="hint">提交将唤起系统邮件客户端，内容发往 {{ email }}；也可直接复制邮箱自行发送。</p>
        <div class="actions">
          <button type="button" class="btn ghost" @click="copyEmail">复制邮箱</button>
          <button type="submit" class="btn primary" :disabled="!ready">发送邮件</button>
        </div>
      </div>
    </form>

    <div v-if="toast" class="toast">{{ toast }}</div>

    <section class="contact-aside">
      <h2>更快解决问题</h2>
      <div class="aside-grid">
        <router-link class="aside-card" to="/guide">
          <b>使用引导</b>
          <span>三步上手书房、上传与 AI</span>
        </router-link>
        <router-link class="aside-card" to="/download">
          <b>客户端下载</b>
          <span>安装包、版本说明与更新</span>
        </router-link>
        <router-link class="aside-card" to="/changelog">
          <b>更新日志</b>
          <span>确认问题是否已在新版本修复</span>
        </router-link>
      </div>
    </section>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { kbConfig } from '@/constants/homeConfig.js'

const email = kbConfig.contact?.email || '505340458@qq.com'
const topics = ['产品使用问题', '功能建议', 'Bug 反馈', '商务 / 合作', '其他']

const form = ref({ topic: '', email: '', message: '' })
const toast = ref('')
const ready = computed(() => form.value.topic && form.value.email && form.value.message)

const submit = () => {
  if (!ready.value) return
  const subject = `[知屿官网] ${form.value.topic}`
  const body = [
    `类型：${form.value.topic}`,
    `联系邮箱：${form.value.email}`,
    '',
    form.value.message,
  ].join('\n')
  const href = `mailto:${email}?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(body)}`
  window.location.href = href
  toast.value = '已尝试打开邮件客户端；若未弹出，请直接发送至 ' + email
  ElMessage.success('已生成邮件，请在邮件客户端中确认发送')
}

const copyEmail = async () => {
  try {
    await navigator.clipboard.writeText(email)
    ElMessage.success('邮箱已复制')
  } catch {
    toast.value = email
  }
}
</script>

<style scoped>
.contact-page { max-width: 720px; margin: 0 auto; padding: 96px 24px 80px; }
.page-header { text-align: center; margin-bottom: 36px; }
.kicker { font-size: 12px; letter-spacing: .18em; color: var(--text2); margin: 0 0 10px; }
.title { font-size: 36px; font-weight: 800; margin: 0 0 14px; color: var(--text1); }
.grad {
  background: linear-gradient(120deg, var(--brand-1), var(--brand-2));
  -webkit-background-clip: text; background-clip: text; color: transparent;
}
.desc { color: var(--text2); line-height: 1.75; margin: 0; }
.mail { color: var(--brand-1); text-decoration: none; font-weight: 600; }
.mail:hover { text-decoration: underline; }

.contact-form {
  border-radius: 20px;
  border: 1px solid var(--border);
  background: color-mix(in srgb, var(--bg-soft) 88%, transparent);
  padding: 28px 26px;
  display: flex; flex-direction: column; gap: 18px;
}
.field { display: flex; flex-direction: column; gap: 8px; }
.label { font-size: 13px; font-weight: 600; color: var(--text1); }
.label em { color: #ef4444; font-style: normal; }
.field select,
.field input,
.field textarea {
  width: 100%;
  border-radius: 12px;
  border: 1px solid var(--border);
  background: var(--bg);
  color: var(--text1);
  padding: 11px 14px;
  font-size: 14px;
  font-family: inherit;
  outline: none;
  resize: vertical;
}
.field select:focus,
.field input:focus,
.field textarea:focus {
  border-color: color-mix(in srgb, var(--brand-1) 55%, var(--border));
}
.form-foot { display: flex; flex-direction: column; gap: 14px; }
.hint { margin: 0; font-size: 12px; color: var(--text2); line-height: 1.6; }
.actions { display: flex; gap: 10px; justify-content: flex-end; flex-wrap: wrap; }
.btn {
  border-radius: 999px; padding: 10px 20px; font-size: 14px; font-weight: 600;
  border: 1px solid var(--border); cursor: pointer; color: var(--text1);
  background: transparent;
}
.btn.primary {
  background: linear-gradient(135deg, rgba(59,130,246,.32), rgba(37,99,235,.2));
  border-color: rgba(59,130,246,.55);
}
.btn.primary:disabled { opacity: .5; cursor: not-allowed; }
.toast {
  margin-top: 14px; padding: 12px 14px; border-radius: 12px;
  background: color-mix(in srgb, var(--brand-1) 12%, transparent);
  border: 1px solid color-mix(in srgb, var(--brand-1) 28%, transparent);
  color: var(--text1); font-size: 13px;
}

.contact-aside { margin-top: 40px; }
.contact-aside h2 { font-size: 16px; margin: 0 0 14px; }
.aside-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px; }
.aside-card {
  display: flex; flex-direction: column; gap: 6px;
  padding: 16px; border-radius: 14px; text-decoration: none;
  background: var(--bg-soft); border: 1px solid var(--border);
  color: var(--text1);
}
.aside-card:hover { border-color: color-mix(in srgb, var(--brand-1) 40%, var(--border)); }
.aside-card b { font-size: 14px; }
.aside-card span { font-size: 12px; color: var(--text2); }

@media (max-width: 720px) {
  .title { font-size: 28px; }
  .aside-grid { grid-template-columns: 1fr; }
  .contact-form { padding: 20px 16px; }
}
</style>
