# -*- coding: utf-8 -*-
"""登录/注册防刷：失败计数、图形验证码、临时锁定（内存，重启失效）。

口径（2026-12-11 yao 问人机验证后补）：
- 账号+IP 维度计数：连错 3 次起要求图形验证码，再错到 8 次锁定 15 分钟，
  锁定期间密码对也拒绝；登录成功清计数。正常一次输对永不见验证码。
- IP 维度兜底（换账号撞库）：同 IP 登录失败 15 次起要验证码，30 次锁 IP。
- 注册按 IP 计数：1 小时内尝试 5 次起要验证码，20 次锁定 30 分钟。
- 验证码后端自生成 PNG（纯标准库，不依赖外部服务，国内可达），
  5 分钟有效、一次性使用。不限制登录设备数。
"""
import base64
import secrets
import struct
import threading
import zlib
from datetime import datetime, timedelta

_LOCK = threading.Lock()
_RECORDS = {}   # key -> {'count', 'lock_until', 'last'}
_CAPTCHAS = {}  # id -> {'answer', 'expires'}

CAPTCHA_AFTER = 3
LOCK_AFTER = 8
LOCK_MINUTES = 15
IP_CAPTCHA_AFTER = 15
IP_LOCK_AFTER = 30
REGISTER_CAPTCHA_AFTER = 5
REGISTER_LOCK_AFTER = 20
REGISTER_LOCK_MINUTES = 30
FAIL_WINDOW = timedelta(minutes=30)
CAPTCHA_TTL = timedelta(minutes=5)
_CAPTCHA_CHARS = 'ABCDEFGHJKMNPQRSTUVWXYZ23456789'  # 去掉易混字符


def _now():
    return datetime.now()


def _prune(now):
    for store, field in ((_RECORDS, 'last'), (_CAPTCHAS, 'expires')):
        dead = [k for k, v in store.items()
                if (v.get(field) and now - v[field] > timedelta(hours=2))]
        for k in dead:
            store.pop(k, None)


def state(key, captcha_after=CAPTCHA_AFTER, lock_after=LOCK_AFTER):
    """返回 (locked_seconds, captcha_required)。"""
    now = _now()
    with _LOCK:
        rec = _RECORDS.get(key)
        if not rec:
            return 0, False
        if rec.get('lock_until') and now < rec['lock_until']:
            return int((rec['lock_until'] - now).total_seconds()) + 1, True
        if rec.get('last') and now - rec['last'] > FAIL_WINDOW:
            _RECORDS.pop(key, None)
            return 0, False
        return 0, rec.get('count', 0) >= captcha_after


def record_fail(key, lock_after=LOCK_AFTER, lock_minutes=LOCK_MINUTES):
    now = _now()
    with _LOCK:
        _prune(now)
        rec = _RECORDS.get(key) or {'count': 0, 'lock_until': None, 'last': None}
        if rec.get('last') and now - rec['last'] > FAIL_WINDOW \
                and not (rec.get('lock_until') and now < rec['lock_until']):
            rec = {'count': 0, 'lock_until': None, 'last': None}
        rec['count'] = rec.get('count', 0) + 1
        rec['last'] = now
        if rec['count'] >= lock_after:
            rec['lock_until'] = now + timedelta(minutes=lock_minutes)
            rec['count'] = 0
        _RECORDS[key] = rec
        return rec


def record_success(*keys):
    with _LOCK:
        for k in keys:
            _RECORDS.pop(k, None)


def clear_account(account):
    """重置密码后解除该账号在所有 IP 下的登录计数/锁定。"""
    prefix = f'login:{account}|'
    with _LOCK:
        for k in [k for k in _RECORDS if k.startswith(prefix)]:
            _RECORDS.pop(k, None)


def human_lock_message(seconds):
    minutes = max(1, (seconds + 59) // 60)
    return f'尝试次数过多，请 {minutes} 分钟后再试'


# ── 图形验证码：5x7 点阵字纯 Python 画 PNG ─────────────────────
_FONT = {
    'A': [0x7E, 0x11, 0x11, 0x11, 0x7E], 'B': [0x7F, 0x49, 0x49, 0x49, 0x36],
    'C': [0x3E, 0x41, 0x41, 0x41, 0x22], 'D': [0x7F, 0x41, 0x41, 0x22, 0x1C],
    'E': [0x7F, 0x49, 0x49, 0x49, 0x41], 'F': [0x7F, 0x09, 0x09, 0x09, 0x01],
    'G': [0x3E, 0x41, 0x49, 0x49, 0x2E], 'H': [0x7F, 0x08, 0x08, 0x08, 0x7F],
    'J': [0x02, 0x01, 0x41, 0x41, 0x3E], 'K': [0x7F, 0x08, 0x14, 0x22, 0x41],
    'M': [0x7F, 0x02, 0x0C, 0x02, 0x7F], 'N': [0x7F, 0x04, 0x08, 0x10, 0x7F],
    'P': [0x7F, 0x09, 0x09, 0x09, 0x06], 'Q': [0x3E, 0x41, 0x51, 0x21, 0x5E],
    'R': [0x7F, 0x09, 0x19, 0x29, 0x46], 'S': [0x26, 0x49, 0x49, 0x49, 0x32],
    'T': [0x01, 0x01, 0x7F, 0x01, 0x01], 'U': [0x3F, 0x40, 0x40, 0x40, 0x3F],
    'V': [0x1F, 0x20, 0x40, 0x20, 0x1F], 'W': [0x3F, 0x40, 0x38, 0x40, 0x3F],
    'X': [0x63, 0x14, 0x08, 0x14, 0x63], 'Y': [0x07, 0x08, 0x70, 0x08, 0x07],
    'Z': [0x61, 0x51, 0x49, 0x45, 0x43],
    '2': [0x42, 0x61, 0x51, 0x49, 0x46], '3': [0x22, 0x41, 0x49, 0x49, 0x36],
    '4': [0x18, 0x14, 0x12, 0x7F, 0x10], '5': [0x7A, 0x49, 0x49, 0x49, 0x30],
    '6': [0x3E, 0x49, 0x49, 0x49, 0x26], '7': [0x01, 0x71, 0x09, 0x05, 0x03],
    '8': [0x36, 0x49, 0x49, 0x49, 0x36], '9': [0x26, 0x49, 0x49, 0x49, 0x3E],
}


def _png(width, height, pixels):
    def chunk(tag, data):
        c = struct.pack('>I', len(data)) + tag + data
        return c + struct.pack('>I', zlib.crc32(tag + data) & 0xffffffff)
    raw = b''.join(b'\x00' + bytes(pixels[y * width * 3:(y + 1) * width * 3])
                   for y in range(height))
    return (b'\x89PNG\r\n\x1a\n'
            + chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(raw))
            + chunk(b'IEND', b''))


def _render(text):
    scale, pad, gap = 4, 10, 6
    cw, ch = 5 * scale, 7 * scale
    width = pad * 2 + len(text) * cw + (len(text) - 1) * gap
    height = pad * 2 + ch
    bg = (247, 243, 236)
    pixels = bytearray(bytes(bg) * width * height)

    def put(x, y, color):
        if 0 <= x < width and 0 <= y < height:
            i = (y * width + x) * 3
            pixels[i:i + 3] = bytes(color)

    # 噪点 + 干扰线
    for _ in range(220):
        put(secrets.randbelow(width), secrets.randbelow(height),
            (190, 175, 150))
    for _ in range(4):
        y0 = secrets.randbelow(height)
        slope = secrets.randbelow(21) - 10
        for x in range(width):
            put(x, y0 + slope * x // max(width, 1), (205, 190, 165))
    ink = [(90, 62, 40), (70, 80, 95), (95, 70, 55), (60, 85, 70)]
    for idx, ch_ in enumerate(text):
        cols = _FONT[ch_]
        color = ink[idx % len(ink)]
        x0 = pad + idx * (cw + gap)
        y0 = pad + secrets.randbelow(5) - 2
        for cx, bits in enumerate(cols):
            for cy in range(7):
                if bits & (1 << cy):
                    for dx in range(scale):
                        for dy in range(scale):
                            put(x0 + cx * scale + dx, y0 + cy * scale + dy, color)
    return _png(width, height, pixels)


def issue_captcha():
    text = ''.join(secrets.choice(_CAPTCHA_CHARS) for _ in range(4))
    cid = secrets.token_hex(16)
    with _LOCK:
        _prune(_now())
        _CAPTCHAS[cid] = {'answer': text, 'expires': _now() + CAPTCHA_TTL}
    return cid, base64.b64encode(_render(text)).decode()


def verify_captcha(cid, answer):
    if not cid or not answer:
        return False
    with _LOCK:
        rec = _CAPTCHAS.pop(cid, None)  # 一次性，答错也作废
    if not rec or rec['expires'] < _now():
        return False
    return secrets.compare_digest(rec['answer'], str(answer).strip().upper())
