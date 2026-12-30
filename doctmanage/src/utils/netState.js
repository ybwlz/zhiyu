// 弱网/断网口径（与 App 一致）：
// - 超时 ≠ 断网 ≠ 服务器错，文案分开说；
// - 请求发出去却没等到回音（超时/断线）时结果不明，不能断言「没生效/没扣币」，
//   要明说可能已经生效、去哪核对；
// - 断网恢复（App.vue 广播 zhiyu:net-recovered）与回前台时，当前页自动刷新，
//   已有旧数据先留旧，不闪骨架、不装空。

import { t } from '../i18n/index.js'
export function classifyNetError(e) {
  if (!e) return 'unknown'
  if (e.code === 'ECONNABORTED' || /timeout/i.test(e.message || '')) return 'timeout'
  const status = e.response?.status
  if (status >= 500) return 'server'
  if (status >= 400) return 'client'
  if (!e.response) return 'offline'
  return 'unknown'
}

// 请求可能已经到达服务器、只是回音没回来：购买/喂食/兑换这类不能说「失败没扣」
export function isUncertainResult(e) {
  const kind = classifyNetError(e)
  return kind === 'timeout' || kind === 'offline'
}

export function netErrorText(e, fallback) {
  const kind = classifyNetError(e)
  if (kind === 'timeout') return t('等太久没等到回应，结果没确认成，可能已经生效了')
  if (kind === 'offline') return t('连不上服务器，可能是网络断了，恢复后会自动刷新')
  if (kind === 'server') return t('服务器开小差了，稍后再试')
  const raw = e?.response?.data?.error
  const msg = typeof raw === 'string' ? raw : raw?.message
  if (msg && !/^[a-z][a-z0-9_]*$/.test(msg)) return msg
  return fallback
}

// 恢复网络 / 回到前台时回调（防抖合并：online 与 visibility 常同时来）。
// foreground=false 时只听恢复广播（页面自己已有 visibilitychange 处理）。
export function onNetRecovered(cb, { foreground = true } = {}) {
  let timer = null
  const fire = () => {
    if (timer) clearTimeout(timer)
    timer = setTimeout(() => { timer = null; cb() }, 600)
  }
  const onVisible = () => { if (!document.hidden) fire() }
  window.addEventListener('zhiyu:net-recovered', fire)
  if (foreground) document.addEventListener('visibilitychange', onVisible)
  return () => {
    if (timer) clearTimeout(timer)
    window.removeEventListener('zhiyu:net-recovered', fire)
    if (foreground) document.removeEventListener('visibilitychange', onVisible)
  }
}
