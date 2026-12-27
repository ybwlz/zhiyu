// 下载版本信息唯一来源：服务器 downloads/version.json + checksums.json。
// 首页 / 下载页 / 更新日志共用这一份，不许各页写死文件名、版本号、大小
// （写死的结果：首页安卓链接指向已下线的 zhiyu-android-debug.apk 全 404，
//  Windows 大小写成约56MB/约32MB，真实安装器约 20MB）。
// 同源优先（官网打开时读本站 /downloads/…），同源读不到再退官网绝对
// 地址（桌面壳 file 协议、本地预览时本站没有 downloads 目录）。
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
  return {
    version: j?.version || '',
    androidBuild: j?.build?.android || 0,
    winBuild: j?.build?.windows || 0,
    apkUrl: j?.apk_url || '',
    winUrl: j?.win_url || '',
    notes: Array.isArray(j?.notes) ? j.notes : [],
  }
}

export async function fetchChecksums() {
  const j = await fetchJson('checksums.json')
  // 服务器格式：顶层就是 { 文件名: { sha256, size } }，兼容旧 { files: … }
  return (j && typeof j === 'object') ? (j.files || j) : {}
}

export function sizeText(checksums, file) {
  const n = checksums?.[file]?.size
  return n ? '约 ' + Math.round(n / 1048576) + 'MB' : ''
}

export function fileNameOf(url) {
  try { return decodeURIComponent(String(url || '').split('/').pop() || '') } catch { return '' }
}
