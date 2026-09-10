# 打包桌面版绿色包（自动更新分发用的 zip）
#
# 输入（需先完成构建）：
#   doctmanage\src-tauri\target\x86_64-pc-windows-gnu\release\zhiyu.exe
#   doctmanage\src-tauri\target\x86_64-pc-windows-gnu\release\WebView2Loader.dll
#   doctmanage\dist-electron\                                   （npx vite build --base=./ --outDir dist-electron）
# 输出：
#   doctmanage\release\知屿-tauri\       绿色目录（知屿.exe + WebView2Loader.dll + dist-electron\）
#   doctmanage\installer-cs\zhiyu-green.zip   同内容 zip（zip 根直接是这三项，供应用内更新解压覆盖）
#
# 之后用 scripts\upload-downloads.py 上传为线上 downloads/zhiyu-win32-x64.zip，并更新 version.json
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot            # documentplatform
$dm   = Join-Path $root 'doctmanage'
$rel  = Join-Path $dm 'src-tauri\target\x86_64-pc-windows-gnu\release'
$out  = Join-Path $dm 'release\知屿-tauri'
$zip  = Join-Path $dm 'installer-cs\zhiyu-green.zip'

$exe  = Join-Path $rel 'zhiyu.exe'
$dll  = Join-Path $rel 'WebView2Loader.dll'
$dist = Join-Path $dm 'dist-electron'
foreach ($p in @($exe, $dll, $dist)) {
  if (-not (Test-Path $p)) { throw "缺少必要产物: $p" }
}

if (Test-Path $out) { Remove-Item -Recurse -Force $out }
New-Item -ItemType Directory -Path $out | Out-Null
Copy-Item $exe (Join-Path $out '知屿.exe')
Copy-Item $dll $out
Copy-Item $dist (Join-Path $out 'dist-electron') -Recurse

if (Test-Path $zip) { Remove-Item -Force $zip }
Compress-Archive -Path (Join-Path $out '*') -DestinationPath $zip -CompressionLevel Optimal

$ver = (Get-Item (Join-Path $out '知屿.exe')).VersionInfo.FileVersion
$mb = [math]::Round((Get-Item $zip).Length / 1MB, 1)
Write-Host "打包完成：$zip  ${mb}MB  版本 $ver"
