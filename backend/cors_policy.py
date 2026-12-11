# -*- coding: utf-8 -*-
"""CORS 策略：按 Origin 动态校验，不再写死某个前端端口。

放行：正式域名（www 与裸域）、本机任意端口（localhost/127.0.0.1，
前端换端口不用改后端）、局域网 http 任意端口（手机/平板联调）。
其余 Origin 一律不回 Access-Control-Allow-Origin，浏览器自行拦下。
额外域名可用环境变量 CORS_EXTRA_ORIGINS（逗号分隔，精确匹配）追加。
"""
import os
import re

from flask_cors import CORS

_ORIGIN_PATTERNS = [
    r'^https://www\.zhiyur\.cn$',
    r'^https://zhiyur\.cn$',
    r'^http://localhost(:\d+)?$',
    r'^http://127\.0\.0\.1(:\d+)?$',
    r'^http://192\.168\.\d{1,3}\.\d{1,3}(:\d+)?$',
    r'^http://10\.\d{1,3}\.\d{1,3}\.\d{1,3}(:\d+)?$',
]
_COMPILED = [re.compile(p) for p in _ORIGIN_PATTERNS]


def _extra_origins():
    raw = os.getenv('CORS_EXTRA_ORIGINS', '')
    return [o.strip() for o in raw.split(',') if o.strip()]


def is_allowed_origin(origin):
    if not origin:
        return False
    if origin in _extra_origins():
        return True
    return any(p.match(origin) for p in _COMPILED)


def apply_cors(app):
    """只注册一次，避免第二次 CORS(app) 用默认全放行覆盖白名单。"""
    origins = list(_ORIGIN_PATTERNS)
    for extra in _extra_origins():
        origins.append('^' + re.escape(extra) + '$')
    CORS(app, resources={r'/api/*': {
        'origins': origins,
        # MCP 客户端（浏览器端）要带的头；Authorization 是钥匙，必须放行
        'allow_headers': ['Authorization', 'Content-Type',
                          'Mcp-Session-Id', 'MCP-Protocol-Version',
                          'Last-Event-ID'],
        'expose_headers': ['Mcp-Session-Id', 'MCP-Protocol-Version'],
        'methods': ['GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'OPTIONS'],
    }})
