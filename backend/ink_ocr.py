# -*- coding: utf-8 -*-
"""手写 OCR 可搜（第一片，2026-12-12）：笔画渲染成图 → tesseract 识别 →
文本存 ink_ocr 索引表 → 搜索时只匹配自己的手写（见 search.py）。

此前手写只有矢量笔画（ink_strokes.strokes，ZYIK 二进制），搜不到字；
handwriting_pages.transcribed_md 是旧手写页的预留字段，没有识别链路。
本模块补链路，不动笔画本体、不改正文：
- decode_strokes：ZYIK v1/v2 解码（格式见 Flutter lib/editor/ink_binary.dart；
  工具码 0 钢笔 1 荧光笔 2 橡皮 3 铅笔 4 毛笔，未知工具跳过该笔不崩）；
- render_png：白底黑字渲染（荧光笔浅灰、橡皮不画），压感影响线宽；
- ocr_blob：临时 PNG 跑 tesseract（chi_sim+eng，与纸 OCR 同引擎同语言包），
  中文之间的空格去掉，免得搜连续词对不上；
- process_ink：按笔画哈希缓存，笔画没变不重复识别，结果 upsert ink_ocr；
- schedule_ink_ocr：建/改手写后后台线程识别（ZHIYU_INK_OCR_AUTO=0 可关，
  测试与无 tesseract 环境靠它关；失败只记日志不连累保存）。

引擎分工：手动识别（POST 端点/回填 --vision）先走视觉模型认手写
（与 AI 看图同一路 deepseek-chat，key 未配或失败回退 tesseract）；
保存后后台自动识别只跑本地 tesseract，不花 API 钱。tesseract 是
印刷体引擎手写识别率有限，认不出的存空文本 status='empty'，
搜索自然不命中，不假装搜得到。
"""
import hashlib
import os
import re
import shutil
import struct
import subprocess
import tempfile
import threading
import base64
import json
import urllib.request

from db import get_conn

OCR_LANGS = 'chi_sim+eng'
OCR_ENGINE = 'tesseract'
OCR_TIMEOUT = 60
MAX_POINTS = 200000      # 单块采样点上限，防脏数据把渲染拖死
RENDER_TARGET_W = 1600   # 渲染图目标宽（px），太小 tesseract 认不出
RENDER_MAX_H = 6000

_TABLE_READY = False


def ensure_ink_ocr_table(cur):
    """建 ink_ocr 表（init_db 与迁移同口径，这里兜底防部署顺序差）。"""
    global _TABLE_READY
    if _TABLE_READY:
        return
    cur.execute("""
        CREATE TABLE IF NOT EXISTS ink_ocr (
            ink_id BIGINT PRIMARY KEY,
            resource_id BIGINT NOT NULL,
            owner_user_id BIGINT NOT NULL,
            text LONGTEXT NOT NULL,
            status VARCHAR(16) NOT NULL DEFAULT 'done',
            engine VARCHAR(32) NOT NULL DEFAULT 'tesseract',
            strokes_hash CHAR(64) NOT NULL DEFAULT '',
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
            INDEX idx_ink_ocr_res (resource_id),
            INDEX idx_ink_ocr_owner (owner_user_id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """)
    _TABLE_READY = True


def ink_ocr_table_exists(cur):
    """搜索侧探表（进程内缓存由 search.py 管）；表不在就当没有手写索引。"""
    cur.execute("SHOW TABLES LIKE 'ink_ocr'")
    return cur.fetchone() is not None


def decode_strokes(blob):
    """ZYIK 二进制 → [{tool,width,points:[(x,y,pressure)]}]；坏数据抛 ValueError。"""
    if isinstance(blob, str):
        blob = blob.encode('latin-1')
    if not blob or len(blob) < 9 or blob[:4] != b'ZYIK':
        raise ValueError('笔画二进制 magic 不对')
    version = blob[4]
    if version not in (1, 2):
        raise ValueError('笔画二进制版本不支持')
    o = 5
    (count,) = struct.unpack_from('<I', blob, o)
    o += 4
    strokes = []
    total_points = 0
    for _ in range(count):
        head = 17 if version == 1 else 33
        if o + head > len(blob):
            raise ValueError('笔画二进制截断')
        tool = blob[o]
        o += 1
        o += 4  # 颜色 ARGB，渲染统一黑字不用
        (width,) = struct.unpack_from('<f', blob, o)
        o += 4
        o += 4  # 页号
        (npts,) = struct.unpack_from('<I', blob, o)
        o += 4
        total_points += npts
        if total_points > MAX_POINTS:
            raise ValueError('笔画采样点过多')
        if version == 2:
            x0, y0, w, h = struct.unpack_from('<ffff', blob, o)
            o += 16
        step = 12 if version == 1 else 20
        if o + npts * step > len(blob):
            raise ValueError('笔画二进制截断')
        points = []
        for _i in range(npts):
            if version == 1:
                x, y, pressure = struct.unpack_from('<fff', blob, o)
            else:
                nx, ny, pressure = struct.unpack_from('<fff', blob, o)
                x, y = x0 + nx * w, y0 + ny * h
            o += step
            points.append((x, y, pressure))
        if tool in (0, 1, 3, 4) and points:  # 橡皮(2)与未知工具不画
            strokes.append({'tool': tool, 'width': width or 2.0,
                            'points': points})
    return strokes


def render_png(strokes):
    """笔画 → PNG bytes（白底）；没笔画返回 None。"""
    pts = [p for s in strokes for p in s['points']]
    if not pts:
        return None
    min_x = min(p[0] for p in pts)
    min_y = min(p[1] for p in pts)
    max_x = max(p[0] for p in pts)
    max_y = max(p[1] for p in pts)
    bw = max(max_x - min_x, 1.0)
    bh = max(max_y - min_y, 1.0)
    scale = RENDER_TARGET_W / bw
    scale = max(0.5, min(scale, 6.0))
    if bh * scale > RENDER_MAX_H:
        scale = RENDER_MAX_H / bh
    pad = 24
    img_w = int(bw * scale) + pad * 2
    img_h = int(bh * scale) + pad * 2
    from PIL import Image, ImageDraw
    img = Image.new('RGB', (img_w, img_h), (255, 255, 255))
    draw = ImageDraw.Draw(img)
    for s in strokes:
        color = (170, 170, 170) if s['tool'] == 1 else (0, 0, 0)
        base_w = s['width'] * scale
        if s['tool'] == 1:
            base_w *= 2.5
        xy = [(pad + (x - min_x) * scale, pad + (y - min_y) * scale, pr)
              for x, y, pr in s['points']]
        if len(xy) == 1:
            r = max(2.0, base_w / 2)
            x, y, _pr = xy[0]
            draw.ellipse([x - r, y - r, x + r, y + r], fill=color)
            continue
        for (x1, y1, p1), (x2, y2, p2) in zip(xy, xy[1:]):
            pr = max(0.0, min(1.0, (p1 + p2) / 2 or 0.5))
            wdt = max(2, int(base_w * (0.4 + 0.9 * pr)))
            draw.line([x1, y1, x2, y2], fill=color, width=wdt)
            r = wdt / 2
            draw.ellipse([x2 - r, y2 - r, x2 + r, y2 + r], fill=color)
    import io
    buf = io.BytesIO()
    img.save(buf, format='PNG')
    return buf.getvalue()


_CJK = r'[\u2e80-\u9fff\uf900-\ufaff]'


def _clean_ocr_text(text):
    """去中文间空格与空行；英文词间空格保留。公式定界一并规范
    （\\( \\)/裸 \\sin 不许漏进正文，见 formula_text）。"""
    lines = []
    for line in (text or '').splitlines():
        line = re.sub(r'(?<=' + _CJK + r')\s+(?=' + _CJK + r')', '', line)
        line = re.sub(r'\s+', ' ', line).strip()
        if line:
            lines.append(line)
    from formula_text import normalize_formula_delimiters
    return normalize_formula_delimiters('\n'.join(lines))


def _vision_ocr(png):
    """视觉模型认手写（同 routes/ai_routes._describe_image 一路）。
    未配 key/失败返回 ''，调用方回退 tesseract。"""
    try:
        from config import DEEPSEEK_API_KEY, DEEPSEEK_CHAT_URL, DEEPSEEK_VISION_MODEL
    except Exception:
        return ''
    if not DEEPSEEK_API_KEY:
        return ''
    data_url = 'data:image/png;base64,' + base64.b64encode(png).decode()
    payload = json.dumps({
        'model': DEEPSEEK_VISION_MODEL,
        'messages': [{'role': 'user', 'content': [
            {'type': 'text', 'text': '这是手写笔记的图片。请逐字转写图中的全部手写文字，'
             '保持原有分行；公式用 LaTeX 写，行内 $...$、独立 $$...$$，不要用 \( \) 或 \[ \] 定界；图不要用方括号描述占位，看不清的图写成引用行「> 图：……」。只输出转写结果，不要解释，'
             '认不出的字用□代替，图中没有文字就输出空。'},
            {'type': 'image_url', 'image_url': {'url': data_url}},
        ]}],
        'max_tokens': 1500,
        'temperature': 0,
    }).encode('utf-8')
    req = urllib.request.Request(DEEPSEEK_CHAT_URL, data=payload, headers={
        'Content-Type': 'application/json',
        'Authorization': 'Bearer ' + DEEPSEEK_API_KEY})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = json.loads(resp.read().decode('utf-8'))
        return (data['choices'][0]['message']['content'] or '').strip()
    except Exception as e:
        print('[ink-ocr] 视觉识别失败，回退本地：', e)
        return ''


def ocr_blob(blob, prefer_vision=False):
    """笔画二进制 → (文本, 错误码/None, 引擎)。错误码同纸 OCR 口径：
    ocr_unavailable（本地引擎缺失且视觉也无结果）/ ocr_failed / bad_strokes。"""
    try:
        strokes = decode_strokes(blob)
    except ValueError:
        return None, 'bad_strokes', OCR_ENGINE
    png = render_png(strokes)
    if png is None:
        return '', None, OCR_ENGINE
    if prefer_vision:
        text = _vision_ocr(png)
        if text:
            return _clean_ocr_text(text), None, 'vision'
    if not shutil.which('tesseract'):
        return None, 'ocr_unavailable', OCR_ENGINE
    fd, path = tempfile.mkstemp(suffix='.png', prefix='ink-ocr-')
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(png)
        proc = subprocess.run(
            ['tesseract', path, 'stdout', '-l', OCR_LANGS, '--psm', '6'],
            capture_output=True, text=True, timeout=OCR_TIMEOUT)
    except subprocess.TimeoutExpired:
        print('[ink-ocr] tesseract 超时')
        return None, 'ocr_failed', OCR_ENGINE
    except Exception as e:
        print('[ink-ocr] tesseract 执行失败：', e)
        return None, 'ocr_failed', OCR_ENGINE
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass
    if proc.returncode != 0:
        print('[ink-ocr] tesseract 退出码 %s：%s'
              % (proc.returncode, (proc.stderr or '')[:300]))
        return None, 'ocr_failed', OCR_ENGINE
    return _clean_ocr_text(proc.stdout), None, OCR_ENGINE


def process_ink(ink_id, prefer_vision=False):
    """识别一块手写并存索引。返回 dict 或 None（墨迹不存在）。
    笔画哈希没变直接回缓存（cached=True），不重复跑 tesseract。"""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id, resource_id, owner_user_id, strokes "
                        "FROM ink_strokes WHERE id=%s", (ink_id,))
            row = cur.fetchone()
            if not row:
                return None
            ensure_ink_ocr_table(cur)
            blob = row['strokes']
            if isinstance(blob, str):
                blob = blob.encode('latin-1')
            digest = hashlib.sha256(blob or b'').hexdigest()
            cur.execute("SELECT text, status, strokes_hash, engine FROM ink_ocr "
                        "WHERE ink_id=%s", (ink_id,))
            old = cur.fetchone()
            if old and old['strokes_hash'] == digest and not (
                    prefer_vision and old.get('engine') != 'vision'):
                return {'ink_id': ink_id, 'resource_id': row['resource_id'],
                        'text': old['text'] or '', 'status': old['status'],
                        'cached': True}
        text, err, engine = ocr_blob(blob, prefer_vision=prefer_vision)
        if err == 'ocr_unavailable':
            status, text = 'unavailable', ''
        elif err:
            status, text = 'failed', ''
        elif text:
            status = 'done'
        else:
            status = 'empty'
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO ink_ocr (ink_id, resource_id, owner_user_id, "
                "text, status, engine, strokes_hash) VALUES (%s,%s,%s,%s,%s,%s,%s) "
                "ON DUPLICATE KEY UPDATE resource_id=VALUES(resource_id), "
                "owner_user_id=VALUES(owner_user_id), text=VALUES(text), "
                "status=VALUES(status), engine=VALUES(engine), "
                "strokes_hash=VALUES(strokes_hash)",
                (ink_id, row['resource_id'], row['owner_user_id'],
                 text or '', status, engine, digest))
        conn.commit()
        return {'ink_id': ink_id, 'resource_id': row['resource_id'],
                'text': text or '', 'status': status, 'cached': False,
                'error': err}
    finally:
        conn.close()


def schedule_ink_ocr(ink_id):
    """建/改手写后后台识别；关开关或起线程失败都静默（保存不受影响）。"""
    if os.environ.get('ZHIYU_INK_OCR_AUTO', '1') == '0':
        return
    def _run():
        try:
            process_ink(ink_id)
        except Exception as e:
            print('[ink-ocr] 后台识别失败 ink=%s：%s' % (ink_id, e))
    try:
        threading.Thread(target=_run, daemon=True,
                         name='ink-ocr-%s' % ink_id).start()
    except Exception:
        pass
