<script setup>
import { ref, computed, onBeforeUnmount } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import toast from '@/utils/toast.js'
import { useAuthStore } from '@/stores/auth.js'
import api from '@/utils/api.js'
import { TERMS_SECTIONS, PRIVACY_SECTIONS } from '@/constants/legal.js'
import { safeRedirect, isEmail } from '@/utils/webAuth.js'
import { humanError } from '@/utils/humanError.js'
import { t, i18nState } from '@/i18n/index.js'

const router = useRouter()
const auth = useAuthStore()
const route = useRoute()

// 登录成功后去哪：带 ?redirect=/zhiyu/xxx 时回原想访问的页（只认 /zhiyu/ 开头的站内地址，防开放重定向），否则回官网首页（2026-12-01：根路径永远是官网，进应用要点头像下拉里的“进入应用”）
const goAfterLogin = () => {
  router.replace(safeRedirect(route.query.redirect))
}

// 登录方式：email = 邮箱登录（验证码，首次自动建号）/ pwd = 密码登录
const tab = ref('email')
const loading = ref(false)
const sending = ref(false)
const countdown = ref(0)

const emailForm = ref({ email: '', code: '' })
const pwdForm = ref({ account: '', password: '' })

// 忘记密码：邮箱验证码 + 新密码（无需登录）
const resetOpen = ref(false)
const resetForm = ref({ email: '', code: '', newPassword: '' })
const resetting = ref(false)
const resetSending = ref(false)
const resetCountdown = ref(0)
let resetTimer = null
onBeforeUnmount(() => { if (resetTimer) clearInterval(resetTimer) })
const sendResetCode = async () => {
  if (resetSending.value || resetCountdown.value > 0) return
  const email = resetForm.value.email.trim()
  if (!email || !emailRule.test(email)) {
    toast.warning(t('请先输入正确的邮箱'))
    return
  }
  resetSending.value = true
  try {
    const res = await auth.sendCode(email)
    if (import.meta.env.DEV && res.dev_code) {
      resetForm.value.code = res.dev_code
      toast.success(t('开发模式：验证码已自动填入（{code}）', { code: res.dev_code }))
    } else if (res.sent === false) {
      toast.error(t('验证码没发出去，稍后再试'))
    } else {
      toast.success(t('验证码已发送到 {email}，10 分钟内有效', { email }))
    }
    resetCountdown.value = 60
    if (resetTimer) clearInterval(resetTimer)
    resetTimer = setInterval(() => {
      resetCountdown.value--
      if (resetCountdown.value <= 0) { clearInterval(resetTimer); resetTimer = null }
    }, 1000)
  } catch (e) {
    toast.error(humanError(e, t('发送失败，稍后再试')))
  } finally {
    resetSending.value = false
  }
}
const doReset = async () => {
  if (resetting.value) return
  const email = resetForm.value.email.trim()
  if (!email || !emailRule.test(email)) {
    toast.warning(t('请输入正确的邮箱'))
    return
  }
  if (!resetForm.value.code.trim()) {
    toast.warning(t('请输入验证码'))
    return
  }
  if (!resetForm.value.newPassword || resetForm.value.newPassword.length < 6) {
    toast.warning(t('新密码至少 6 位'))
    return
  }
  resetting.value = true
  try {
    await api.post('/auth/reset-password', { email, code: resetForm.value.code.trim(), new_password: resetForm.value.newPassword })
    toast.success(t('密码已重置，其他设备已下线，请用新密码重新登录'))
    resetOpen.value = false
    resetForm.value = { email: '', code: '', newPassword: '' }
    tab.value = 'pwd'
    pwdForm.value.account = email
  } catch (e) {
    const msg = humanError(e, t('重置失败，稍后再试'))
    toast.error(msg)
    if (String(e?.response?.data?.error || '').includes('验证码已过期') || String(e?.response?.data?.error || '').includes('错误次数过多')) resetCountdown.value = 0
  } finally {
    resetting.value = false
  }
}

const openReset = () => {
  resetForm.value.email = isEmail(pwdForm.value.account) ? pwdForm.value.account.trim() : ''
  resetOpen.value = true
}

// 验证码倒计时定时器（组件卸载时清理）
let codeTimer = null
onBeforeUnmount(() => { if (codeTimer) clearInterval(codeTimer) })

// 条款：默认不勾选，首次登录（自动建号）必须勾选
const agree = ref(false)
const legalOpen = ref(false)
const legalType = ref('terms')
const legalSections = computed(() => (legalType.value === 'terms' ? TERMS_SECTIONS : PRIVACY_SECTIONS))
const openLegal = (type) => {
  legalType.value = type
  // 移动端弹窗；PC 端跳独立页面（文字更多）
  if (window.innerWidth <= 720) legalOpen.value = true
  else router.push(type === 'terms' ? '/terms' : '/privacy')
}

const emailRule = /^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$/

// 发送验证码：60s 倒计时；开发模式（后端未配 SMTP）自动填充 dev_code 方便本地调试
const sendCode = async () => {
  if (sending.value || countdown.value > 0) return
  const email = emailForm.value.email.trim()
  if (!email || !emailRule.test(email)) {
    toast.warning(t('请先输入正确的邮箱'))
    return
  }
  sending.value = true
  try {
    const res = await auth.sendCode(email)
    // dev_code 只在开发构建里生效：生产构建会被 tree-shake 掉，永远不会自动填验证码
    if (import.meta.env.DEV && res.dev_code) {
      emailForm.value.code = res.dev_code
      toast.success(t('开发模式：验证码已自动填入（{code}）', { code: res.dev_code }))
    } else if (res.sent === false) {
      toast.error(t('验证码没发出去，稍后再试'))
    } else {
      toast.success(t('验证码已发送到 {email}，10 分钟内有效', { email }))
    }
    countdown.value = 60
    if (codeTimer) clearInterval(codeTimer)
    codeTimer = setInterval(() => {
      countdown.value--
      if (countdown.value <= 0) { clearInterval(codeTimer); codeTimer = null }
    }, 1000)
  } catch (e) {
    toast.error(humanError(e, t('发送失败，稍后再试')))
  } finally {
    sending.value = false
  }
}

// 邮箱登录（首次自动建号）
const doEmailLogin = () => {
  if (loading.value) return
  if (!agree.value) {
    toast.warning(t('请先阅读并同意《服务条款》和《隐私协议》'))
    return
  }
  const email = emailForm.value.email.trim()
  if (!email || !emailRule.test(email)) {
    toast.warning(t('请输入正确的邮箱'))
    return
  }
  if (!emailForm.value.code.trim()) {
    toast.warning(t('请输入验证码'))
    return
  }
  loading.value = true
  try {
    auth.codeLogin({ email, code: emailForm.value.code.trim(), agree: agree.value }).then((u) => {
      toast.success(t('欢迎来到知屿，{name}', { name: u.nickname || u.username }))
      goAfterLogin()
    }).catch((e) => {
      const msg = humanError(e, t('登录失败，稍后再试'))
      toast.error(msg)
      if (String(e?.response?.data?.error || '').includes('验证码已过期') || String(e?.response?.data?.error || '').includes('错误次数过多')) countdown.value = 0
    }).finally(() => { loading.value = false })
  } catch (e) {
    toast.error(humanError(e, t('登录失败，稍后再试')))
    loading.value = false
  }
}

// 图形验证码：连错 3 次后后端要求（login_guard），网页端必须能填，
// 否则错几次就永远登不进去。点图换一张，答错自动换新图。
const captcha = ref({ id: '', image: '', text: '', required: false })
const loadCaptcha = async () => {
  try {
    const res = await api.get('/auth/captcha')
    captcha.value.id = res.data.captcha_id
    captcha.value.image = 'data:image/png;base64,' + res.data.image
    captcha.value.text = ''
  } catch (e) { /* 拉不到图时提交会再报，点图可重试 */ }
}

// 密码登录（邮箱或用户名）
const doPwdLogin = () => {
  if (loading.value) return
  const account = pwdForm.value.account.trim()
  if (!account) {
    toast.warning(t('请输入邮箱或用户名'))
    return
  }
  if (!pwdForm.value.password) {
    toast.warning(t('请输入密码'))
    return
  }
  if (captcha.value.required && !captcha.value.text.trim()) {
    toast.warning(t('请输入图片里的验证码'))
    return
  }
  loading.value = true
  try {
    const cap = captcha.value.required
      ? { captcha_id: captcha.value.id, captcha: captcha.value.text.trim() } : null
    auth.login(account, pwdForm.value.password, cap).then((u) => {
      toast.success(t('欢迎回来，{name}', { name: u.nickname || u.username }))
      goAfterLogin()
    }).catch((e) => {
      toast.error(humanError(e, t('登录失败，稍后再试')))
      if (e?.response?.data?.captcha_required) {
        captcha.value.required = true
        loadCaptcha()
      }
    }).finally(() => { loading.value = false })
  } catch (e) {
    toast.error(humanError(e, t('登录失败，稍后再试')))
    loading.value = false
  }
}
</script>

<template>
  <div class="login-page">
    <div class="login-card">
      <div class="login-brand">
        <span class="brand-mark">✦</span>
        <h1 class="brand-name">{{ $t('知屿') }}</h1>
        <p class="brand-tagline">{{ $t('把散落的笔记，汇成一座知识岛') }}</p>
      </div>

      <div v-if="!resetOpen" class="login-tabs">
        <button class="tab-btn" :class="{ on: tab === 'email' }" @click="tab = 'email'">{{ $t('邮箱登录') }}</button>
        <button class="tab-btn" :class="{ on: tab === 'pwd' }" @click="tab = 'pwd'">{{ $t('密码登录') }}</button>
      </div>

      <!-- 找回密码：页面内表单（填东西不用弹窗） -->
      <div v-if="resetOpen" class="login-fields">
        <p class="reset-title">{{ $t('找回密码') }}</p>
        <div class="field">
          <label class="field-label">{{ $t('邮箱') }}</label>
          <el-input v-model="resetForm.email" :aria-label="$t('邮箱')" :placeholder="$t('注册时用的邮箱')" clearable type="email" autocomplete="email" inputmode="email" autocapitalize="off" @keyup.enter="doReset" />
        </div>
        <div class="field">
          <label class="field-label">{{ $t('验证码') }}</label>
          <div class="code-row">
            <el-input v-model="resetForm.code" :aria-label="$t('验证码')" :placeholder="$t('6 位验证码')" clearable inputmode="numeric" autocomplete="one-time-code" @keyup.enter="doReset" />
            <el-button class="code-btn" :disabled="resetCountdown > 0 || resetSending" @click="sendResetCode">
              {{ resetCountdown > 0 ? $t('{n}s 后重发', { n: resetCountdown }) : (resetSending ? $t('发送中…') : $t('获取验证码')) }}
            </el-button>
          </div>
        </div>
        <div class="field">
          <label class="field-label">{{ $t('新密码') }}</label>
          <el-input v-model="resetForm.newPassword" :aria-label="$t('新密码')" type="password" :placeholder="$t('至少 6 位')" show-password autocomplete="new-password" @keyup.enter="doReset" />
        </div>
        <el-button class="submit-btn" type="primary" :loading="resetting" @click="doReset">{{ $t('重置密码') }}</el-button>
        <p class="login-hint">{{ $t('重置后其他设备会下线，要用新密码重新登录') }} · <button type="button" class="hint-link" @click="resetOpen = false">{{ $t('返回登录') }}</button></p>
      </div>

      <!-- 邮箱登录（首次自动建号） -->
      <div v-else-if="tab === 'email'" class="login-fields">
        <div class="field">
          <label class="field-label">{{ $t('邮箱') }}</label>
          <el-input v-model="emailForm.email" :aria-label="$t('邮箱')" :placeholder="$t('用于接收验证码')" clearable type="email" autocomplete="email" inputmode="email" autocapitalize="off" @keyup.enter="doEmailLogin" />
        </div>
        <div class="field">
          <label class="field-label">{{ $t('验证码') }}</label>
          <div class="code-row">
            <el-input v-model="emailForm.code" :aria-label="$t('验证码')" :placeholder="$t('6 位验证码')" clearable inputmode="numeric" autocomplete="one-time-code" @keyup.enter="doEmailLogin" />
            <el-button class="code-btn" :disabled="countdown > 0 || sending" @click="sendCode">
              {{ countdown > 0 ? $t('{n}s 后重发', { n: countdown }) : (sending ? $t('发送中…') : $t('获取验证码')) }}
            </el-button>
          </div>
        </div>
        <label class="agree-row">
          <input v-model="agree" type="checkbox" class="agree-check" />
          <span class="agree-text">{{ $t('我已阅读并同意') }}
            <button type="button" class="agree-link" @click.prevent="openLegal('terms')">{{ $t('《服务条款》') }}</button> {{ $t('和') }}
            <button type="button" class="agree-link" @click.prevent="openLegal('privacy')">{{ $t('《隐私协议》') }}</button>
          </span>
        </label>
        <el-button class="submit-btn" type="primary" :loading="loading" @click="doEmailLogin">{{ $t('登录 / 注册') }}</el-button>
        <p class="login-hint">{{ $t('第一次用这个邮箱登录会自动创建账号，不用单独注册') }}</p>
      </div>

      <!-- 密码登录 -->
      <div v-else class="login-fields">
        <div class="field">
          <label class="field-label">{{ $t('邮箱或用户名') }}</label>
          <el-input v-model="pwdForm.account" :aria-label="$t('邮箱或用户名')" :placeholder="$t('邮箱（老用户也可用原用户名）')" clearable autocomplete="username" autocapitalize="off" @keyup.enter="doPwdLogin" />
        </div>
        <div class="field">
          <label class="field-label">{{ $t('密码') }}</label>
          <el-input v-model="pwdForm.password" :aria-label="$t('密码')" type="password" :placeholder="$t('密码')" show-password autocomplete="current-password" @keyup.enter="doPwdLogin" />
        </div>
        <div v-if="captcha.required" class="field">
          <label class="field-label">{{ $t('图片验证码（连错几次后需要）') }}</label>
          <div class="code-row">
            <el-input v-model="captcha.text" :aria-label="$t('图片验证码')" :placeholder="$t('图片里的字符')" clearable autocapitalize="characters" autocomplete="off" @keyup.enter="doPwdLogin" />
            <button type="button" class="captcha-img" :title="$t('换一张')" :aria-label="$t('验证码图片，点一下换一张')" @click="loadCaptcha">
              <img v-if="captcha.image" :src="captcha.image" :alt="$t('验证码')" />
              <span v-else>{{ $t('换一张') }}</span>
            </button>
          </div>
        </div>
        <el-button class="submit-btn" type="primary" :loading="loading" @click="doPwdLogin">{{ $t('登 录') }}</el-button>
        <p class="login-hint">{{ $t('没有密码？') }}<button type="button" class="hint-link" @click="tab = 'email'">{{ $t('用邮箱验证码登录') }}</button> · <button type="button" class="hint-link" @click="openReset">{{ $t('忘记密码？') }}</button></p>
      </div>
    </div>


    <!-- 条款 / 协议弹窗（移动端） -->
    <Teleport to="body">
      <Transition name="legal-fade">
        <div v-if="legalOpen" class="legal-mask" @click.self="legalOpen = false">
          <div class="legal-modal" role="dialog" aria-modal="true" :aria-label="$t(legalType === 'terms' ? '知屿服务条款' : '知屿隐私协议')" v-trap="() => legalOpen = false">
            <div class="legal-modal-head">
              <h3>{{ $t(legalType === 'terms' ? '知屿 · 服务条款' : '知屿 · 隐私协议') }}</h3>
              <button class="legal-close" type="button" :aria-label="$t('关闭')" @click="legalOpen = false">✕</button>
            </div>
            <div class="legal-modal-body">
              <p v-if="i18nState.locale === 'en'" class="lm-note">{{ $t('本页为英文译文；如有出入，以中文版为准。') }}</p>
              <section v-for="sec in legalSections" :key="sec.title" class="lm-sec">
                <h4 class="lm-sec-title">{{ $t(sec.title) }}</h4>
                <p v-for="(p, j) in sec.paras" :key="j" class="lm-para">{{ $t(p) }}</p>
              </section>
            </div>
            <div class="legal-modal-foot">
              <button class="legal-ok" type="button" @click="legalOpen = false">{{ $t('我知道了') }}</button>
            </div>
          </div>
        </div>
      </Transition>
    </Teleport>
  </div>
</template>

<style scoped>
.login-page {
  min-height: 100vh;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 64px 20px 40px;
  box-sizing: border-box;
  background: transparent;
}
.login-card {
  width: 400px;
  max-width: 100%;
  padding: 28px 28px 22px;
  border-radius: 22px;
  background: var(--card-bg);
  border: 1px solid var(--border);
  box-shadow: var(--shadow-1);
  backdrop-filter: blur(16px);
}
.login-brand { text-align: center; margin-bottom: 16px; }
.brand-mark {
  display: inline-flex;
  width: 46px; height: 46px;
  border-radius: 14px;
  background: linear-gradient(135deg, var(--brand-1), var(--brand-2));
  color: #fff;
  align-items: center;
  justify-content: center;
  font-size: 22px;
  box-shadow: 0 8px 22px color-mix(in srgb, var(--brand-1) 45%, transparent);
}
.brand-name { font-size: 19px; font-weight: var(--fw-xbold); margin: var(--sp-3) 0 var(--sp-1); color: var(--text1); }
.brand-tagline { font-size: var(--fs-md); color: var(--text2); margin: 0; }

.login-tabs {
  display: flex;
  gap: 6px;
  padding: var(--sp-1);
  border-radius: 999px;
  background: var(--btn-bg);
  border: 1px solid var(--border);
  margin-bottom: 20px;
}
.tab-btn {
  flex: 1;
  border: none;
  background: transparent;
  color: var(--text2);
  font-size: 14px;
  font-weight: 500;
  padding: var(--sp-2) 0;
  border-radius: 999px;
  cursor: pointer;
  transition: all .2s;
}
.tab-btn.on {
  background: var(--card-bg);
  color: var(--text1);
  box-shadow: var(--shadow-1);
  font-weight: var(--fw-semi);
}

.login-fields { display: flex; flex-direction: column; gap: 14px; }
.field { display: flex; flex-direction: column; gap: 6px; }
.field-label { font-size: var(--fs-md); color: var(--text2); }

.code-row {
  display: flex;
  gap: var(--sp-2);
  width: 100%;
}
.code-row .el-input { flex: 1; }
.code-btn {
  flex-shrink: 0;
  border-radius: 999px;
  border: 1px solid var(--border);
  color: var(--text2);
  background: var(--btn-bg);
}
.code-btn:hover:not(:disabled) {
  color: var(--brand-1);
  border-color: color-mix(in srgb, var(--brand-1) 45%, transparent);
}

.submit-btn {
  width: 100%;
  margin-top: 6px;
  border: none;
  border-radius: 999px;
  font-size: var(--fs-base);
  font-weight: var(--fw-semi);
  background: linear-gradient(135deg, var(--brand-1), var(--brand-2));
}
.submit-btn:hover { opacity: .92; }

.reset-title { font-size: var(--fs-lg); font-weight: var(--fw-bold); color: var(--text1); margin: 0; }
.captcha-img {
  flex-shrink: 0; height: 40px; min-width: 104px; padding: 0 6px;
  border: 1px solid var(--border); border-radius: 10px; background: var(--btn-bg);
  color: var(--text2); cursor: pointer; display: inline-flex; align-items: center; justify-content: center;
}
.captcha-img img { height: 34px; display: block; }
.login-hint { text-align: center; font-size: 12.5px; color: var(--text2); margin: 14px 0 0; }
.hint-link { border: none; background: none; padding: 0; font: inherit;
  color: var(--brand-1);
  font-weight: var(--fw-semi);
  cursor: pointer;
}
.hint-link:hover { text-decoration: underline; }

/* ── 条款勾选 ── */
.agree-row {
  display: flex;
  align-items: flex-start;
  gap: var(--sp-2);
  margin: var(--sp-1) 0 14px;
  cursor: pointer;
  user-select: none;
}
.agree-check {
  flex-shrink: 0;
  margin-top: 3px;
  width: 15px;
  height: 15px;
  accent-color: var(--brand-1);
  cursor: pointer;
}
.agree-text {
  font-size: 12.5px;
  color: var(--text2);
  line-height: 1.7;
}
.agree-link { border: none; background: none; padding: 0; font: inherit;
  font-weight: var(--fw-bold);
  color: var(--brand-1);
  cursor: pointer;
  text-decoration: underline;
  text-underline-offset: 3px;
  text-decoration-color: color-mix(in srgb, var(--brand-1) 45%, transparent);
}
.agree-link:active { opacity: .8; }

/* ── 条款弹窗（移动端全屏） ── */
.legal-mask {
  position: fixed;
  inset: 0;
  z-index: 500;
  background: color-mix(in srgb, var(--bg) 78%, transparent);
  backdrop-filter: blur(6px);
  display: flex;
  align-items: center;
  justify-content: center;
}
.legal-modal {
  width: 92vw;
  max-width: 560px;
  height: 84vh;
  max-height: 720px;
  display: flex;
  flex-direction: column;
  background: var(--bg-soft);
  border: 1px solid var(--border);
  border-radius: var(--r-xl);
  box-shadow: var(--shadow-1);
  overflow: hidden;
}
.legal-modal-head {
  flex-shrink: 0;
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: var(--sp-4) 20px;
  border-bottom: 1px solid var(--border);
}
.legal-modal-head h3 {
  margin: 0;
  font-size: var(--fs-lg);
  font-weight: var(--fw-bold);
  color: var(--text1);
}
.legal-close {
  border: none;
  background: var(--btn-bg);
  width: 30px;
  height: 30px;
  border-radius: 50%;
  color: var(--text2);
  font-size: var(--fs-md);
  cursor: pointer;
  transition: all .2s;
}
.legal-close:hover { color: var(--brand-1); }
.lm-note {
  margin: 0 0 16px; padding: 10px 14px; border-radius: 12px;
  background: rgba(154, 106, 53, .1); border: 1px solid rgba(154, 106, 53, .3);
  font-size: 13px; line-height: 1.7; overflow-wrap: anywhere;
}
.legal-modal-body {
  flex: 1;
  overflow-y: auto;
  padding: 18px 20px var(--sp-6);
  -webkit-overflow-scrolling: touch;
}
.lm-sec { margin-bottom: 22px; }
.lm-sec-title {
  font-size: var(--fs-base);
  font-weight: var(--fw-bold);
  color: var(--text1);
  margin: 0 0 10px;
  padding-bottom: var(--sp-2);
  border-bottom: 1px solid var(--border);
}
.lm-para {
  font-size: 13.5px;
  line-height: 1.8;
  color: var(--text2);
  margin: 0 0 10px;
}
.lm-para:last-child { margin-bottom: 0; }
.legal-modal-foot {
  flex-shrink: 0;
  padding: var(--sp-3) 20px;
  border-top: 1px solid var(--border);
  text-align: center;
}
.legal-ok {
  width: 100%;
  padding: 11px 0;
  border: none;
  border-radius: 999px;
  font-size: 14px;
  font-weight: var(--fw-semi);
  color: #fff;
  cursor: pointer;
  background: linear-gradient(120deg, var(--brand-1), var(--brand-2));
}
.legal-fade-enter-active, .legal-fade-leave-active { transition: opacity .2s ease; }
.legal-fade-enter-from, .legal-fade-leave-to { opacity: 0; }

/* ── P1-2：基础断点（本页无空状态）── */
@media (max-width: 900px) {
  .legal-modal { width: 94vw; height: 86vh; }
}
@media (max-width: 480px) {
  .login-page { padding: 72px var(--sp-4) var(--sp-8); }
  .login-card { padding: 26px 20px 22px; border-radius: 18px; }
  .brand-mark { width: 42px; height: 42px; font-size: var(--fs-xl); }
  .code-btn { padding: 0 var(--sp-3); font-size: 12.5px; }
  .legal-modal-head, .legal-modal-body { padding-left: var(--sp-4); padding-right: var(--sp-4); }
}
/* 触屏：页签与提交按钮点按区垫到 44px */
@media (hover: none) and (pointer: coarse) {
  .tab-btn, .submit-btn { min-height: 44px; }
}

/* mobile390-touch：输入框/获取验证码手机上够高，协议行整行可点 */
@media (max-width: 768px) {
  .el-input__wrapper { min-height: 44px; }
  .el-button { min-height: 44px; }
  .agree-row { min-height: 44px; }
  .agree-link { padding: 12px 0; }
}

</style>
