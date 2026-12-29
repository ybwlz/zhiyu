<!-- 官网 · 联系我们（独立页，对标开放平台 contact：说明 + 表单 + 邮箱） -->
<template>
  <div class="kb-site contact-page">
    <div class="st-grain" aria-hidden="true"></div>
    <div class="st-wrap narrow">
      <header class="st-head">
        <p class="st-kicker">CONTACT · 联系我们</p>
        <h1 class="st-title">联系我们</h1>
        <p class="st-desc">
          如果您有任何有关产品使用、功能建议、Bug 反馈或合作意向，请填写以下表单，或直接发送邮件至
          <a class="st-link" :href="'mailto:' + email">{{ email }}</a>。我们会尽快和您取得联系。
        </p>
      </header>

      <form class="contact-form st-card reveal" @submit.prevent="submit">
        <label class="st-field">
          <span>反馈分类 <em>*</em></span>
          <select v-model="form.topic" class="st-input" required>
            <option value="" disabled>请选择</option>
            <option v-for="t in topics" :key="t" :value="t">{{ t }}</option>
          </select>
        </label>

        <label class="st-field">
          <span>您的邮箱 <em>*</em></span>
          <input v-model.trim="form.email" class="st-input" type="email" required aria-label="方便我们回复您" placeholder="方便我们回复您" />
        </label>

        <label class="st-field">
          <span>问题或建议描述 <em>*</em></span>
          <textarea v-model.trim="form.message" class="st-input" rows="6" required aria-label="请尽量描述清楚使用场景、版本与复现步骤" placeholder="请尽量描述清楚使用场景、版本与复现步骤"></textarea>
        </label>

        <div class="form-foot">
          <p class="hint">提交将唤起系统邮件客户端，内容发往 {{ email }}；也可直接复制邮箱自行发送。</p>
          <div class="actions">
            <button type="button" class="st-btn" @click="copyEmail">复制邮箱</button>
            <button type="submit" class="st-btn solid" :disabled="!ready">发送邮件</button>
          </div>
        </div>
      </form>

      <div v-if="hintText" class="toast">{{ hintText }}</div>

      <div v-if="submitted" class="submit-done st-card reveal">
        <h3 class="done-title"><AppIcon name="check" />反馈已生成</h3>
        <dl class="done-rows">
          <div><dt>反馈分类</dt><dd>{{ submitted.topic }}</dd></div>
          <div><dt>联系邮箱</dt><dd>{{ submitted.email }}</dd></div>
          <div><dt>发送时间</dt><dd>{{ submitted.time }}</dd></div>
        </dl>
        <p class="done-note">请在弹出的邮件客户端中确认发送；我们会在 3 个工作日内回复到你的邮箱。目前反馈走邮件发送，暂无系统工单号——如需跟进，请直接回复我们发给你的邮件。</p>
        <button type="button" class="st-btn" @click="resetForm">再发一条</button>
      </div>

      <section class="contact-aside reveal">
        <header class="st-sec-head">
          <p class="st-sec-kicker">FASTER · 更快解决问题</p>
          <h2 class="st-sec-title">先看看这些</h2>
        </header>
        <div class="aside-list">
          <router-link class="aside-row" to="/guide">
            <div><b>使用引导</b><span>三步上手书房、上传与 AI</span></div>
            <HomeIcon name="arrow" class="aside-arrow" />
          </router-link>
          <router-link class="aside-row" to="/download">
            <div><b>客户端下载</b><span>安装包、版本说明与更新</span></div>
            <HomeIcon name="arrow" class="aside-arrow" />
          </router-link>
          <router-link class="aside-row" to="/changelog">
            <div><b>更新日志</b><span>确认问题是否已在新版本修复</span></div>
            <HomeIcon name="arrow" class="aside-arrow" />
          </router-link>
        </div>
      </section>
    </div>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import toast from '@/utils/toast.js'

import { kbConfig } from '@/constants/homeConfig.js'
import '@/design/site.css'
import { useSiteReveal } from '@/design/siteReveal.js'
import AppIcon from '@/design/AppIcon.vue'
import HomeIcon from '@/views/HomeIcon.vue'

useSiteReveal()

const email = kbConfig.contact?.email || '505340458@qq.com'
// 反馈分类（审计 P1-23：Bug / 建议 / 其他）；分类随提交一起发给后端（目前走邮件主题与正文）
const topics = ['Bug 反馈', '功能建议', '产品使用问题', '商务 / 合作', '其他']

const form = ref({ topic: '', email: '', message: '' })
const hintText = ref('')  // 页内提示条（与全局 toast 工具同名会撞，改名）
const submitted = ref(null)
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
  // 先渲染确认面板，再唤起邮件客户端（mailto 跳转可能中断后续 JS）
  submitted.value = {
    topic: form.value.topic,
    email: form.value.email,
    time: new Date().toLocaleString('zh-CN', { hour12: false }),
  }
  window.location.href = href
  hintText.value = '已尝试打开邮件客户端；若未弹出，请直接发送至 ' + email
  toast.success('已生成邮件，请在邮件客户端中确认发送')
}

const resetForm = () => {
  form.value = { topic: '', email: '', message: '' }
  submitted.value = null
  hintText.value = ''
}

const copyEmail = async () => {
  try {
    await navigator.clipboard.writeText(email)
    toast.success('邮箱已复制')
  } catch {
    hintText.value = email
  }
}
</script>

<style scoped>
.contact-page { background: var(--st-bg); }

.contact-form {
  padding: 30px 28px;
  display: flex;
  flex-direction: column;
  gap: 20px;
}
.form-foot { display: flex; flex-direction: column; gap: var(--sp-4); }
.hint { margin: 0; font-size: 12.5px; color: var(--st-mute); line-height: 1.7; }
.actions { display: flex; gap: 10px; justify-content: flex-end; flex-wrap: wrap; }
.toast {
  margin-top: var(--sp-4);
  padding: 13px var(--sp-4);
  border-radius: 14px;
  background: rgba(154, 106, 53, .1);
  border: 1px solid rgba(154, 106, 53, .3);
  color: var(--st-ink);
  font-size: 13.5px;
  line-height: 1.7;
}

/* 提交确认：分类/邮箱/时间 + 跟进说明（暂无系统工单号，见正文说明） */
.submit-done { margin-top: var(--sp-4); padding: var(--sp-6) 26px; }
.done-title {
  display: flex; align-items: center; gap: var(--sp-2);
  margin: 0 0 var(--sp-4); font-size: 17px; font-family: var(--st-serif);
}
.done-title :deep(svg) { width: 19px; height: 19px; color: var(--st-copper); }
.done-rows { margin: 0 0 14px; display: flex; flex-direction: column; gap: var(--sp-2); }
.done-rows > div { display: flex; gap: var(--sp-3); font-size: 14px; }
.done-rows dt { color: var(--st-mute); flex-shrink: 0; }
.done-rows dd { margin: 0; overflow-wrap: break-word; min-width: 0; }
.done-note { margin: 0 0 var(--sp-4); font-size: 13.5px; color: var(--st-mute); line-height: 1.8; }

.contact-aside { margin-top: 64px; }
.aside-list { margin: 0; padding: 0; }
.aside-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--sp-4);
  padding: 18px 6px;
  border-top: 1px solid var(--st-line);
  text-decoration: none;
  color: var(--st-ink);
}
.aside-list .aside-row:last-child { border-bottom: 1px solid var(--st-line); }
.aside-row b { display: block; font-size: var(--fs-lg); font-weight: var(--fw-bold); margin-bottom: 3px; transition: color .2s ease; }
.aside-row span span { display: block; font-size: var(--fs-md); color: var(--st-mute); }
.aside-arrow { width: 17px !important; height: 17px !important; color: var(--st-copper); opacity: .45; transition: opacity .2s ease, transform .2s ease; }
.aside-row:hover b { color: var(--st-copper); }
.aside-row:hover .aside-arrow { opacity: 1; transform: translateX(3px); }

@media (max-width: 720px) {
  .contact-form { padding: 22px 18px; }
  .actions .st-btn { flex: 1; }
}
</style>
