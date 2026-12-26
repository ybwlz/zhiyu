# -*- coding: utf-8 -*-
"""分享深链的服务器验证文件（2026-12-26）。

App 侧深链已就绪（Android VIEW + zhiyu://、iOS zhiyu:// scheme），
但 https 分享链接要在装了 App 时直接进 App，还差服务器侧两个文件：
- /.well-known/assetlinks.json（Android App Links 验证）
- /.well-known/apple-app-site-association（iOS 通用链接）

线上由 nginx 直出 dist 里的静态文件（doctmanage/public/.well-known/，
构建时拷进 dist）；这里再挂一份同内容路由兜底（nginx 若改走代理
也不丢），两处一致性有测试守着（test_deeplink_share_1226）。

遗留（查不到不许编）：
- Apple Team ID 仓内与签名目录都没有，AASA 的 appIDs 先空着；
  拿到 Team ID 后填 ["<TeamID>.cn.zhiyur.zhiyu"]，且 iOS 工程要加
  associated-domains entitlement，通用链接才真正生效。
- AndroidManifest 的 VIEW intent-filter 还没加 android:autoVerify，
  assetlinks 就绪后需 App 侧补上并重新打包，https 链接才会自动进 App
  （在此之前 zhiyu:// 唤起与系统选择打开不受影响）。
"""
import json

from flask import Blueprint, Response

bp = Blueprint('deeplink', __name__)

# 新发布密钥证书 SHA-256（signing-new/README.md 复核，build 53 起）
_ANDROID_FINGERPRINT = (
    "CF:BD:B1:7F:36:4C:0A:EE:EF:4D:92:91:2C:FB:09:AF:"
    "C3:07:AF:D8:A5:4B:F4:FA:37:17:F7:4C:73:56:99:78")

ASSETLINKS = [{
    "relation": ["delegate_permission/common.handle_all_urls"],
    "target": {
        "namespace": "android_app",
        "package_name": "cn.zhiyur.zhiyu",
        "sha256_cert_fingerprints": [_ANDROID_FINGERPRINT],
    },
}]

# 路径只覆盖分享类路由（与 App 深链解析口一致），官网/应用其余
# 页面不抢，浏览器里照常打开。
AASA = {
    "applinks": {
        "details": [{
            # 待填 Apple Team ID：["<TeamID>.cn.zhiyur.zhiyu"]
            "appIDs": [],
            "components": [
                {"/": "/zhiyu/notes/*"},
                {"/": "/zhiyu/user/*"},
                {"/": "/zhiyu/series/*"},
                {"/": "/zhiyu/mcp-pair"},
            ],
        }],
    },
}


def _json_response(payload):
    return Response(json.dumps(payload, ensure_ascii=False),
                    mimetype='application/json')


@bp.route('/.well-known/assetlinks.json', methods=['GET'])
def assetlinks():
    return _json_response(ASSETLINKS)


@bp.route('/.well-known/apple-app-site-association', methods=['GET'])
def apple_app_site_association():
    return _json_response(AASA)
