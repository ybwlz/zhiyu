import { defineStore } from 'pinia'
import { ref } from 'vue'
import api from '@/utils/api.js'
import { enforceOwnedTheme } from '@/design/theme.js'

export const useAuthStore = defineStore('auth', () => {
  const token = ref(localStorage.getItem('kb_token') || '')
  const user = ref(JSON.parse(localStorage.getItem('kb_user') || 'null'))
  const isLogin = ref(!!token.value)

  const setAuth = (t, u) => {
    token.value = t
    user.value = u
    isLogin.value = !!t
    localStorage.setItem('kb_token', t)
    localStorage.setItem('kb_user', JSON.stringify(u))
    // 全局宠物等常驻组件靠这个清旧账号残留（不随页面重挂）
    window.dispatchEvent(new CustomEvent('zhiyu:auth-changed'))
  }

  const clearAuth = () => {
    token.value = ''
    user.value = null
    isLogin.value = false
    localStorage.removeItem('kb_token')
    localStorage.removeItem('kb_user')
    // 付费主题是账号的：退出后不留给下一个人/游客（免费主题保留）
    enforceOwnedTheme([])
    window.dispatchEvent(new CustomEvent('zhiyu:auth-changed'))
  }

  const login = async (account, password, captcha = null) => {
    const body = { email: account, password }
    if (captcha?.captcha_id) { body.captcha_id = captcha.captcha_id; body.captcha = captcha.captcha }
    const res = await api.post('/auth/login', body)
    setAuth(res.data.token, res.data.user)
    return res.data.user
  }

  // 验证码登录即注册：首次使用自动建号（须同意条款）
  const codeLogin = async ({ email, code, agree }) => {
    const res = await api.post('/auth/code-login', { email, code, agree })
    setAuth(res.data.token, res.data.user)
    return res.data.user
  }

  const sendCode = async (email) => {
    const res = await api.post('/auth/send-code', { email })
    return res.data
  }

  const register = async ({ email, code, password, nickname }) => {
    const res = await api.post('/auth/register', { email, code, password, nickname })
    return res.data
  }

  const logout = async () => {
    try { await api.post('/auth/logout') } catch (e) { /* 忽略 */ }
    clearAuth()
  }

  const updateProfile = async (payload) => {
    const res = await api.put('/user/profile', payload)
    if (user.value) {
      for (const k of ['nickname', 'home_signature', 'bio', 'interests', 'avatar', 'likes_public', 'favorites_public', 'search_visible', 'online_visible', 'read_receipts', 'annotations_public', 'profile_visible', 'following_public', 'dm_permission', 'gender', 'birthday', 'region']) {
        if (payload[k] !== undefined) user.value[k] = payload[k]
      }
      localStorage.setItem('kb_user', JSON.stringify(user.value))
    }
    return res.data
  }

  const uploadAvatar = async (file) => {
    const fd = new FormData()
    fd.append('avatar', file)
    const res = await api.post('/user/avatar', fd)
    if (user.value) {
      user.value.avatar = res.data.avatar
      localStorage.setItem('kb_user', JSON.stringify(user.value))
    }
    return res.data
  }

  // 启动时校验 token 是否仍有效
  const fetchMe = async () => {
    if (!token.value) return null
    try {
      const res = await api.get('/auth/me')
      user.value = res.data
      localStorage.setItem('kb_user', JSON.stringify(res.data))
      return res.data
    } catch (e) {
      // 只有 401 是真过期；断网/服务器抖动不清登录态，别把人误登出
      if (e?.response?.status === 401) clearAuth()
      return null
    }
  }

  // 多标签页同步：别的标签登出/登录，本页跟上，不留假登录态
  const syncFromStorage = () => {
    const t = localStorage.getItem('kb_token') || ''
    if (t === token.value) return
    token.value = t
    user.value = JSON.parse(localStorage.getItem('kb_user') || 'null')
    isLogin.value = !!t
    window.dispatchEvent(new CustomEvent('zhiyu:auth-changed'))
  }

  return { token, user, isLogin, syncFromStorage, login, codeLogin, register, sendCode, logout, fetchMe, updateProfile, uploadAvatar, setAuth, clearAuth }
})