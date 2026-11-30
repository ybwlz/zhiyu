// 本机构建号（应用内更新比对用）
//
// version（package.json，如 1.15.0）相同不代表是同一构建：同一 version 可能多次构建
// （如手机上装的 build25 也是 1.15.0），只比 version 字符串会漏掉这些更新。
// 比对规则（isNewer）：远程 version 更新，或 version 相同但对应平台的 build 号更大，
// 都算有新版；version.json 里没有 build 字段时退回只比 version（兼容旧服务端）。
//
// 下次打新构建时，由构建方同步更新这里的数字，并同步更新 downloads/version.json
// 里的 build 字段；两边数字一致时不弹提示。
//   - android：打 APK 的构建，当前 build26
//   - windows：打 Windows 安装包 / 绿色包的构建，当前 build11
// 网页版（浏览器打开）没有 build 概念，不走应用内更新，localBuild() 返回 0。
import pkg from '../package.json'
import { isAndroidApp, isDesktopApp } from './utils/env.js'

export const BUILD_INFO = {
  version: pkg.version,
  android: 26,
  windows: 11,
}

export function cmpVer(a, b) {
  const pa = String(a || '').split('.').map((x) => parseInt(x, 10) || 0)
  const pb = String(b || '').split('.').map((x) => parseInt(x, 10) || 0)
  for (let i = 0; i < Math.max(pa.length, pb.length); i++) {
    const d = (pa[i] || 0) - (pb[i] || 0)
    if (d) return d
  }
  return 0
}

// 当前平台对应的本机 build 号；网页版（非客户端）返回 0
export function localBuild() {
  if (isAndroidApp()) return BUILD_INFO.android
  if (isDesktopApp()) return BUILD_INFO.windows
  return 0
}

// version.json 里对应本平台的 build 号；旧版 version.json 没有 build 字段时返回 0
export function remoteBuild(d) {
  const b = d && d.build
  if (!b || typeof b !== 'object') return 0
  if (isAndroidApp()) return Number(b.android) || 0
  if (isDesktopApp()) return Number(b.windows) || 0
  return 0
}

// 有新版：远程 version 更新，或 version 相同但对应平台 build 更大
export function isNewer(d) {
  if (!d || !d.version) return false
  const v = cmpVer(d.version, BUILD_INFO.version)
  if (v > 0) return true
  if (v === 0 && remoteBuild(d) > localBuild()) return true
  return false
}

// “不再提醒”的存储键：version+build（如 1.15.0-26）。只存 version 的话，
// 同版本的新 build 也会被旧的忽略记录静默掉。没有 build 字段时退回只存 version。
export function dismissKey(d) {
  if (!d || !d.version) return ''
  const b = remoteBuild(d)
  return b > 0 ? `${d.version}-${b}` : String(d.version)
}
