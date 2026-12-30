// 网页界面语言（2026-12-30 第一刀）：跟随系统/中文/English，切换即时生效。
// 用法：模板 {{ $t('设置') }}、:placeholder="$t('搜索')"；脚本 import { t }。
// 以中文原文为 key：缺译回退中文原文，永不露 key；用户内容不经 t()、不译。
// 带参数：t('共 {n} 篇', { n })，中英词条都用 {name} 占位。
import { reactive } from 'vue'
import shell from './en-shell.js'
import home from './en-home.js'
import squareDocs from './en-square-docs.js'
import messages from './en-messages.js'
import settingsLogin from './en-settings-login.js'
import library from './en-library.js'
import readerEditor from './en-reader-editor.js'
import profileMallPet from './en-profile-mall-pet.js'
import aiUtils from './en-ai-utils.js'
import study from './en-study.js'
import tasksSeries from './en-tasks-series.js'
import social from './en-social.js'
import adminPanel from './en-admin-panel.js'
import site from './en-site.js'
import tools4 from './en-tools4.js'
import changelog from './en-changelog.js'
import serverCopy from './en-server-copy.js'

export const EN = { ...shell, ...home, ...squareDocs, ...messages, ...settingsLogin, ...library, ...readerEditor, ...profileMallPet, ...aiUtils, ...study, ...tasksSeries, ...social, ...adminPanel, ...site, ...tools4, ...changelog, ...serverCopy }
export const LANGUAGE_KEY = 'zhiyu_language'

export const i18nState = reactive({ pref: 'system', locale: 'zh' })

export function normalizePref(v) {
  return ['system', 'zh', 'en'].includes(v) ? v : 'system'
}

export function resolveLocale(pref, navLang) {
  const p = normalizePref(pref)
  if (p !== 'system') return p
  const lang = String(navLang ?? (typeof navigator !== 'undefined' ? navigator.language : 'zh')).toLowerCase()
  return lang.startsWith('en') ? 'en' : 'zh'
}

function apply(pref) {
  i18nState.pref = normalizePref(pref)
  i18nState.locale = resolveLocale(i18nState.pref)
  if (typeof document !== 'undefined' && document.documentElement) {
    document.documentElement.lang = i18nState.locale === 'en' ? 'en' : 'zh-CN'
  }
  return i18nState.pref
}

export function initI18n() {
  let saved = null
  try { saved = localStorage.getItem(LANGUAGE_KEY) } catch (e) { /* 忽略 */ }
  return apply(saved)
}

export function setLanguage(pref) {
  const p = apply(pref)
  try { localStorage.setItem(LANGUAGE_KEY, p) } catch (e) { /* 忽略 */ }
  return p
}

export function t(zh, params) {
  // 读 locale 建立响应式依赖：模板里切换语言即时重渲染，不刷新页面
  let s = i18nState.locale === 'en' ? (EN[zh] ?? zh) : zh
  if (params) {
    for (const [k, v] of Object.entries(params)) s = s.split(`{${k}}`).join(String(v))
  }
  return s
}
