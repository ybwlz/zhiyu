// 下载版本信息唯一来源：服务器 downloads/version.json + checksums.json。
// 首页 / 下载页 / 更新日志共用这一份，不许各页写死文件名、版本号、大小
// （写死的结果：首页安卓链接指向已下线的 zhiyu-android-debug.apk 全 404，
//  Windows 大小写成约56MB/约32MB，真实安装器约 20MB）。
// 同源优先（官网打开时读本站 /downloads/…），同源读不到再退官网绝对
// 地址（桌面壳 file 协议、本地预览时本站没有 downloads 目录）。
import { t as tr, i18nState } from '../i18n/index.js'
const PROD = 'https://www.zhiyur.cn/downloads/'

async function fetchJson(name) {
  const urls = ['/downloads/' + name, PROD + name]
  let lastErr = null
  for (const url of urls) {
    try {
      const r = await fetch(url, { cache: 'no-store' })
      if (!r.ok) throw new Error(String(r.status))
      return await r.json()
    } catch (e) { lastErr = e }
  }
  throw lastErr || new Error('fetch failed')
}

// 安装包文件地址：网页里走同源根路径（download 属性才生效），
// 非 http(s)（桌面壳）走官网绝对地址。
export function downloadFileUrl(name) {
  if (typeof location !== 'undefined' && /^https?:$/.test(location.protocol)) {
    return '/downloads/' + name
  }
  return PROD + name
}

export async function fetchVersionInfo() {
  const j = await fetchJson('version.json')
  // 200 但缺字段（部署半截/文件写坏）不许当成功：页面会显空版本号、
  // Windows 卡装作现行版。抛错走各页的失败明说+重试。
  if (!j || !j.version || !(j.build?.android > 0) || !(j.build?.windows > 0) || !j.apk_url) {
    throw new Error(tr('版本信息不完整'))
  }
  return {
    version: j.version,
    androidBuild: j.build.android,
    winBuild: j.build.windows,
    apkUrl: j.apk_url,
    winUrl: j.win_url || '',
    notes: Array.isArray(j.notes) ? j.notes : [],
  }
}

export async function fetchChecksums() {
  const j = await fetchJson('checksums.json')
  // 服务器格式：顶层就是 { 文件名: { sha256, size } }，兼容旧 { files: … }
  const cs = (j && typeof j === 'object') ? (j.files || j) : {}
  // 空/畸形不许当成功：页面会静默没有大小和校验和，用户以为不用核对
  const ok = Object.values(cs).some((e) => e && /^[0-9a-f]{64}$/.test(e.sha256 || '') && e.size > 0)
  if (!ok) throw new Error(tr('校验和信息不完整'))
  return cs
}

export function sizeText(checksums, file) {
  const n = checksums?.[file]?.size
  return n ? tr('约 {n}MB', { n: Math.round(n / 1048576) }) : ''
}

// 裸大小（40MB，不带「约/About」）：页面自己套 $t('约 {size}') 时用这个，
// 别拿 sizeText 剥中文前缀——英文档 sizeText 是 About 40MB，剥不掉
// 再套一层就成 about About 40MB（2026-12-31 游客复走实证）。
export function sizeMbText(checksums, file) {
  const n = checksums?.[file]?.size
  return n ? `${Math.round(n / 1048576)}MB` : ''
}

// Windows 包是不是明显落后手机版：build 差 20 以上算旧版，页面必须
// 明说旧、别顶手机版 v 号装新（2026-12-28 核：win build 12 对手机
// build 86）。新包追上来差值缩小，明说自动消失，不用改文案。
export function winStale(winBuild, androidBuild) {
  return winBuild > 0 && androidBuild > 0 && androidBuild - winBuild >= 20
}

// 安装包文件在服务器上的更新日期（HEAD 的 last-modified），读不到
// 返回 ''，页面就不显日期、不编。日期不写死，换新包自动跟上。
export async function fetchFileUpdated(url) {
  try {
    const r = await fetch(url, { method: 'HEAD', cache: 'no-store' })
    const lm = r.headers.get('last-modified')
    if (!r.ok || !lm) return ''
    const d = new Date(lm)
    if (isNaN(d)) return ''
    return i18nState.locale === 'en'
    ? d.toLocaleDateString('en-US', { year: 'numeric', month: 'short', day: 'numeric' })
    : `${d.getFullYear()} 年 ${d.getMonth() + 1} 月 ${d.getDate()} 日`
  } catch { return '' }
}

export function fileNameOf(url) {
  try { return decodeURIComponent(String(url || '').split('/').pop() || '') } catch { return '' }
}
