# -*- coding: utf-8 -*-
"""AI 设置与自带密钥（BYOK）：模型目录、用户设置读写、密钥加密、调用凭据解析。

三层口径（yao 2026-12-11 定）：免费额度（平台密钥）/ 自带密钥（走自己账、
不限平台额度）/ 会员以后。密钥纪律：加密落库、只用于本人请求、接口只回尾号、
绝不回显明文、绝不进日志（本模块不打印任何密钥相关内容）。
"""
import base64
import hashlib
import json
import os
import urllib.error
import urllib.request

from config import DEEPSEEK_API_KEY, DEEPSEEK_RESPONSES_MODEL, FREE_AI_QUOTA
from db import get_conn

# 后端配置的可用模型列表。能力口径与现有链路一致，不编造：
# - deepseek-v4-flash：Responses API 主力，服务端联网搜索 + function 工具，
#   出题/总结/改写都走它；看图不走它（看图单独走 deepseek-chat 视觉路）。
# - deepseek-chat：Chat Completions，能看图；没有服务端联网搜索。
# 生成文件（PPT 等）两个模型都不直接产出文件，如实标不支持。
AI_MODELS = [
    {
        'id': 'deepseek-v4-flash',
        'name': 'DeepSeek V4 Flash',
        'name_en': 'DeepSeek V4 Flash',
        'desc': '日常主力，快，能联网查资料',
        'desc_en': 'Everyday workhorse — fast, and can search the web',
        'capabilities': {
            'vision': False,
            'web_search': True,
            'questions': True,
            'file_generation': False,
        },
    },
    {
        'id': 'deepseek-chat',
        'name': 'DeepSeek Chat',
        'name_en': 'DeepSeek Chat',
        'desc': '能看图片，不能联网',
        'desc_en': 'Can see images, no web access',
        'capabilities': {
            'vision': True,
            'web_search': False,
            'questions': True,
            'file_generation': False,
        },
    },
]
DEFAULT_MODEL_ID = DEEPSEEK_RESPONSES_MODEL if any(
    m['id'] == DEEPSEEK_RESPONSES_MODEL for m in AI_MODELS) else AI_MODELS[0]['id']

CAPABILITY_LABELS = {
    'vision': '看图',
    'web_search': '联网搜索',
    'questions': '出题',
    'file_generation': '生成文件',
}
CAPABILITY_LABELS_EN = {
    'vision': 'Vision',
    'web_search': 'Web search',
    'questions': 'Question generation',
    'file_generation': 'File generation',
}


def model_by_id(model_id):
    for m in AI_MODELS:
        if m['id'] == model_id:
            return m
    return None


def ensure_ai_settings_table(cur):
    cur.execute("""CREATE TABLE IF NOT EXISTS user_ai_settings (
        user_id BIGINT PRIMARY KEY,
        model_id VARCHAR(64) NOT NULL DEFAULT 'deepseek-v4-flash',
        web_search_enabled TINYINT NOT NULL DEFAULT 1,
        byok_key_enc TEXT NULL,
        byok_key_tail VARCHAR(8) NULL,
        byok_enabled TINYINT NOT NULL DEFAULT 0,
        updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")


# ── 密钥加密（Fernet，密钥由环境变量派生）──

def _fernet():
    secret = (os.getenv('AI_KEY_ENCRYPTION_SECRET') or '').strip()
    if not secret:
        # 退而用数据库口令派生：生产 .env 必有 DB_PASSWORD，
        # 保证没单独配加密密钥时也能加密落库，绝不明文存。
        secret = (os.getenv('DB_PASSWORD') or '').strip()
    if not secret:
        return None
    from cryptography.fernet import Fernet
    key = base64.urlsafe_b64encode(hashlib.sha256(secret.encode('utf-8')).digest())
    return Fernet(key)


def encrypt_key(plain):
    f = _fernet()
    if f is None:
        raise RuntimeError('服务器还没配好密钥加密，暂时不能保存自带密钥')
    return f.encrypt(plain.encode('utf-8')).decode('ascii')


def decrypt_key(enc):
    f = _fernet()
    if f is None or not enc:
        return ''
    try:
        return f.decrypt(enc.encode('ascii')).decode('utf-8')
    except Exception:
        return ''


# ── 设置读写 ──

def get_ai_settings(user_id):
    """返回归一化设置 dict；无记录给默认。byok 明文绝不出现在返回值里。"""
    row = None
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            ensure_ai_settings_table(cur)
            cur.execute(
                "SELECT model_id, web_search_enabled, byok_key_enc, byok_key_tail, "
                "byok_enabled FROM user_ai_settings WHERE user_id=%s", (user_id,))
            row = cur.fetchone()
        conn.commit()
    except Exception:
        row = None
    finally:
        conn.close()
    model_id = (row or {}).get('model_id') or DEFAULT_MODEL_ID
    if model_by_id(model_id) is None:
        model_id = DEFAULT_MODEL_ID
    return {
        'model_id': model_id,
        'web_search_enabled': bool((row or {}).get('web_search_enabled', 1)),
        'byok_configured': bool((row or {}).get('byok_key_enc')),
        'byok_key_tail': (row or {}).get('byok_key_tail') or '',
        'byok_enabled': bool((row or {}).get('byok_enabled', 0)),
        '_byok_key_enc': (row or {}).get('byok_key_enc') or '',
    }


def save_ai_settings(user_id, *, model_id=None, web_search_enabled=None,
                     byok_enabled=None, byok_plain_key=None, clear_byok=False):
    """部分更新。byok_plain_key 非空时加密落库并只留尾号；clear_byok 删密钥。"""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            ensure_ai_settings_table(cur)
            cur.execute(
                "INSERT INTO user_ai_settings (user_id) VALUES (%s) "
                "ON DUPLICATE KEY UPDATE user_id=user_id", (user_id,))
            sets, params = [], []
            if model_id is not None:
                sets.append("model_id=%s"); params.append(model_id)
            if web_search_enabled is not None:
                sets.append("web_search_enabled=%s")
                params.append(1 if web_search_enabled else 0)
            if byok_enabled is not None:
                sets.append("byok_enabled=%s")
                params.append(1 if byok_enabled else 0)
            if byok_plain_key:
                sets.append("byok_key_enc=%s")
                params.append(encrypt_key(byok_plain_key))
                sets.append("byok_key_tail=%s")
                params.append(byok_plain_key[-4:])
                sets.append("byok_enabled=1")
            if clear_byok:
                sets.append("byok_key_enc=NULL")
                sets.append("byok_key_tail=NULL")
                sets.append("byok_enabled=0")
            if sets:
                cur.execute(
                    "UPDATE user_ai_settings SET " + ", ".join(sets) +
                    " WHERE user_id=%s", params + [user_id])
        conn.commit()
    finally:
        conn.close()


def quota_info(user_id, settings=None):
    settings = settings or get_ai_settings(user_id)
    used = bonus = 0
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT ai_used, ai_quota_bonus FROM users WHERE id=%s",
                        (user_id,))
            u = cur.fetchone() or {}
            used = u.get('ai_used') or 0
            bonus = u.get('ai_quota_bonus') or 0
    except Exception:
        pass
    finally:
        conn.close()
    total = FREE_AI_QUOTA + bonus
    unlimited = bool(settings['byok_configured'] and settings['byok_enabled'])
    return {
        'used': used,
        'total': total,
        'remaining': max(total - used, 0),
        'unlimited': unlimited,
    }


def resolve_ai_credential(user_id):
    """一次 AI 调用该用什么：{api_key, model_id, web_search, byok, unlimited}。

    自带密钥开着且能解开 → 用用户密钥、不限平台额度；
    否则平台密钥。联网开关关掉或模型不支持联网 → web_search=False。
    """
    settings = get_ai_settings(user_id) if user_id else {
        'model_id': DEFAULT_MODEL_ID, 'web_search_enabled': True,
        'byok_configured': False, 'byok_enabled': False, '_byok_key_enc': '',
    }
    model = model_by_id(settings['model_id']) or AI_MODELS[0]
    byok_key = ''
    if settings['byok_configured'] and settings['byok_enabled']:
        byok_key = decrypt_key(settings['_byok_key_enc'])
    byok = bool(byok_key)
    return {
        'api_key': byok_key or DEEPSEEK_API_KEY,
        'model_id': model['id'],
        'web_search': bool(settings['web_search_enabled']
                           and model['capabilities']['web_search']),
        'byok': byok,
        'unlimited': byok,
    }


def validate_byok_key(plain_key, timeout=15):
    """拿密钥去 DeepSeek 验真。返回 (ok, 人话错误)。绝不把密钥写进错误/日志。"""
    key = (plain_key or '').strip()
    if len(key) < 16 or len(key) > 256 or any(c.isspace() for c in key):
        return False, '这串密钥看着不对，检查一下有没有复制完整'
    req = urllib.request.Request(
        'https://api.deepseek.com/models',
        headers={'Authorization': 'Bearer ' + key},
        method='GET',
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode('utf-8'))
        if isinstance(data, dict) and data.get('data'):
            return True, ''
        return False, '密钥没通过验证，确认一下是不是 DeepSeek 的密钥'
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            return False, '密钥无效，DeepSeek 那边不认这串密钥'
        if e.code == 402:
            return False, '密钥是对的，但这个账号余额不足，先去 DeepSeek 充值'
        return False, '验证密钥时 DeepSeek 返回了错误（%s），稍后再试' % e.code
    except Exception:
        return False, '现在连不上 DeepSeek 验证密钥，检查网络后重试'
