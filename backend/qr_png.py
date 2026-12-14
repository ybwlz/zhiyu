# -*- coding: utf-8 -*-
"""极小二维码 PNG 生成（字节模式、纠错等级 M、版本 1-6）。

为什么自己写：后端已有 Pillow 但没有二维码库，为一张配对图引入
新依赖不划算（部署机还要装包）。这里只实现配对链接需要的子集：
UTF-8 字节模式、M 级纠错、固定掩码 0（格式信息与掩码一致即可，
扫码器照常认）。黑点白底、四周 4 模块静区，Pillow 画 PNG。
"""
import io

# 版本 -> (数据码字总数, 每块纠错码字, 块数, 对齐图案中心, 余数位)
_M_TABLE = {
    1: (16, 10, 1, [], 0),
    2: (28, 16, 1, [6, 18], 7),
    3: (44, 26, 1, [6, 22], 7),
    4: (64, 18, 2, [6, 26], 7),
    5: (86, 24, 2, [6, 30], 7),
    6: (108, 16, 4, [6, 34], 7),
}

# GF(256) 指数/对数表（本原多项式 x^8+x^4+x^3+x^2+1）
_EXP = [0] * 512
_LOG = [0] * 256
_x = 1
for _i in range(255):
    _EXP[_i] = _x
    _LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D
for _i in range(255, 512):
    _EXP[_i] = _EXP[_i - 255]


def _gf_mul(a, b):
    return _EXP[_LOG[a] + _LOG[b]] if a and b else 0


def _rs_generator(n):
    poly = [1]
    for i in range(n):
        poly = _poly_mul(poly, [1, _EXP[i]])
    return poly


def _poly_mul(p, q):
    out = [0] * (len(p) + len(q) - 1)
    for i, a in enumerate(p):
        for j, b in enumerate(q):
            out[i + j] ^= _gf_mul(a, b)
    return out


def _rs_encode(data, n_ec):
    gen = _rs_generator(n_ec)
    out = list(data) + [0] * n_ec
    for i in range(len(data)):
        coef = out[i]
        if coef:
            for j, g in enumerate(gen):
                out[i + j] ^= _gf_mul(g, coef)
    return out[len(data):]


def _data_codewords(payload, version):
    data_total = _M_TABLE[version][0]
    bits = []

    def put(value, length):
        for i in range(length - 1, -1, -1):
            bits.append((value >> i) & 1)

    put(0b0100, 4)               # 字节模式
    put(len(payload), 8)         # 长度（版本 1-9 字节模式 8 位）
    for b in payload:
        put(b, 8)
    capacity = data_total * 8
    put(0, min(4, capacity - len(bits)))          # 终止符
    while len(bits) % 8:
        bits.append(0)
    pads = (0xEC, 0x11)
    i = 0
    while len(bits) < capacity:
        put(pads[i % 2], 8)
        i += 1
    return [int(''.join(str(b) for b in bits[i:i + 8]), 2)
            for i in range(0, capacity, 8)]


def _final_bits(payload):
    version = None
    for v in sorted(_M_TABLE):
        if 4 + 8 + len(payload) * 8 <= _M_TABLE[v][0] * 8:
            version = v
            break
    if version is None:
        raise ValueError('内容太长，超出二维码版本 6-M 容量')
    data_total, ec_per_block, n_blocks, _align, remainder = \
        _M_TABLE[version]
    data = _data_codewords(payload, version)
    per_block = data_total // n_blocks
    blocks = [data[i * per_block:(i + 1) * per_block]
              for i in range(n_blocks)]
    ecs = [_rs_encode(b, ec_per_block) for b in blocks]
    codewords = []
    for i in range(per_block):
        for b in blocks:
            codewords.append(b[i])
    for i in range(ec_per_block):
        for e in ecs:
            codewords.append(e[i])
    bits = []
    for cw in codewords:
        for i in range(7, -1, -1):
            bits.append((cw >> i) & 1)
    bits.extend([0] * remainder)
    return version, bits


def _format_bits(mask):
    # 纠错等级 M 指示位 00；BCH(15,5) 生成多项式 0x537，掩码 0x5412
    data = (0b00 << 3) | mask
    rem = data
    for _ in range(10):
        rem = (rem << 1) ^ ((rem >> 9) * 0x537)
    return ((data << 10) | (rem & 0x3FF)) ^ 0x5412


def qr_matrix(text):
    """返回 (version, matrix)，matrix 为 list[list[bool]]，True=黑。"""
    payload = text.encode('utf-8')
    version, bits = _final_bits(payload)
    size = 17 + 4 * version
    m = [[None] * size for _ in range(size)]

    def set_mod(r, c, v):
        if 0 <= r < size and 0 <= c < size:
            m[r][c] = v

    # 定位图案 + 分隔符
    for r0, c0 in ((0, 0), (0, size - 7), (size - 7, 0)):
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                r, c = r0 + dr, c0 + dc
                if not (0 <= r < size and 0 <= c < size):
                    continue
                inside = 0 <= dr <= 6 and 0 <= dc <= 6
                ring = inside and (dr in (0, 6) or dc in (0, 6))
                core = 2 <= dr <= 4 and 2 <= dc <= 4
                m[r][c] = bool(ring or core)
    # 时序图案
    for i in range(8, size - 8):
        m[6][i] = m[i][6] = (i % 2 == 0)
    # 对齐图案
    centers = _M_TABLE[version][3]
    for r in centers:
        for c in centers:
            if m[r][c] is not None:
                continue
            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    m[r + dr][c + dc] = (
                        max(abs(dr), abs(dc)) != 1)
    # 暗模块
    m[size - 8][8] = True
    # 预留格式信息区
    for i in range(9):
        if m[8][i] is None:
            m[8][i] = False
        if m[i][8] is None:
            m[i][8] = False
    for i in range(8):
        if m[8][size - 1 - i] is None:
            m[8][size - 1 - i] = False
        if m[size - 1 - i][8] is None:
            m[size - 1 - i][8] = False
    m[size - 8][8] = True

    # 数据填充：右下角起两列一组向上蛇形，跳过第 6 列，掩码 0
    idx = 0
    upward = True
    col = size - 1
    while col > 0:
        if col == 6:
            col -= 1
        rows = range(size - 1, -1, -1) if upward else range(size)
        for r in rows:
            for c in (col, col - 1):
                if m[r][c] is None:
                    bit = bits[idx] if idx < len(bits) else 0
                    idx += 1
                    if (r + c) % 2 == 0:      # 掩码 0
                        bit ^= 1
                    m[r][c] = bool(bit)
        upward = not upward
        col -= 2

    # 格式信息（两份）
    fmt = _format_bits(0)
    fbits = [(fmt >> i) & 1 for i in range(14, -1, -1)]
    pos1 = ([(8, i) for i in range(6)] + [(8, 7), (8, 8), (7, 8)]
            + [(5 - i, 8) for i in range(6)])
    pos2 = ([(size - 1 - i, 8) for i in range(7)]
            + [(8, size - 8 + i) for i in range(8)])
    for (r, c), b in zip(pos1, fbits):
        m[r][c] = bool(b)
    for (r, c), b in zip(pos2, fbits):
        m[r][c] = bool(b)
    m[size - 8][8] = True
    return version, m


def qr_png_bytes(text, scale=10, border=4):
    """黑点白底 PNG 字节。scale=每模块像素，border=静区模块数。"""
    from PIL import Image
    _version, m = qr_matrix(text)
    size = len(m)
    px = (size + border * 2) * scale
    img = Image.new('L', (px, px), 255)
    black = Image.new('L', (scale, scale), 0)
    for r, row in enumerate(m):
        for c, v in enumerate(row):
            if v:
                img.paste(black, ((c + border) * scale,
                                  (r + border) * scale))
    buf = io.BytesIO()
    img.save(buf, format='PNG')
    return buf.getvalue()
