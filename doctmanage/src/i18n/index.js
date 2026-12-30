// 网页界面语言（2026-12-30 第一刀）：跟随系统/中文/English，切换即时生效。
// 用法：模板 {{ $t('设置') }}、:placeholder="$t('搜索')"；脚本 import { t }。
// 以中文原文为 key：缺译回退中文原文，永不露 key；用户内容不经 t()、不译。
// 带参数：t('共 {n} 篇', { n })，中英词条都用 {name} 占位。
// 同一中文不同语境译法不同时分 key：t('用户', { ctx: 'admin' }) 查词典
// '用户|admin'，查不到回退默认译文；中文模式永远显示原文，不受 ctx 影响。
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
import toolball from './en-toolball.js'
import legalRest from './en-legal-rest.js'
import finalSweep from './en-final.js'
import serverErrors from './en-server-errors.js'

export const EN = { ...shell, ...home, ...squareDocs, ...messages, ...settingsLogin, ...library, ...readerEditor, ...profileMallPet, ...aiUtils, ...study, ...tasksSeries, ...social, ...adminPanel, ...site, ...tools4, ...changelog, ...serverCopy, ...toolball, ...legalRest, ...finalSweep, ...serverErrors }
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

// 服务端下发文案双语（2026-12-31）：静态目录类文案后端同时下发中文
// 原字段与 *_en 英文字段。英文模式优先 *_en；*_en 为空（用户自创内容
// 如自定义宠物名、管理员改过的商品名，或旧服务端没下发）回退 t() 词典
// 映射/原文——用户内容自然不译。中文模式永远原样。
export function localized(zh, en) {
  if (i18nState.locale === 'en' && en) return en
  return t(zh)
}
export function serverText(obj, field) {
  if (!obj) return ''
  return localized(obj[field], obj[`${field}_en`])
}

export function t(zh, params) {
  // 读 locale 建立响应式依赖：模板里切换语言即时重渲染，不刷新页面
  const ctx = params && typeof params.ctx === 'string' ? params.ctx : ''
  let s = zh
  if (i18nState.locale === 'en') {
    s = (ctx ? EN[`${zh}|${ctx}`] : undefined) ?? EN[zh] ?? zh
  }
  if (params) {
    for (const [k, v] of Object.entries(params)) {
      if (k === 'ctx') continue
      s = s.split(`{${k}}`).join(String(v))
    }
  }
  return s
}
