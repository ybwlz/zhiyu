// 墨迹层（P2-25）：Perfect Freehand 渲染核心 + 矢量笔画工具。
// 存储只存归一化点列 [[x, y, pressure], ...]（x/y ∈ [0,1]，相对页面），
// 渲染时再换算成像素调 getStroke() 生成压感描边；不存图片。
import { getStroke } from 'perfect-freehand'

// perfect-freehand 1.x 只导出 getStroke；描边多边形 → SVG path 用官方文档同款实现
//（https://github.com/steveruizok/perfect-freehand README 的 getSvgPathFromStroke）
function getSvgPathFromStroke(points, closed = true) {
  const len = points.length
  if (len < 4) return ''
  let a = points[0]
  let b = points[1]
  const c = points[2]
  let result = `M${a[0].toFixed(2)},${a[1].toFixed(2)} Q${b[0].toFixed(2)},${b[1].toFixed(2)} ${((a[0] + b[0]) / 2).toFixed(2)},${((a[1] + b[1]) / 2).toFixed(2)} T`
  for (let i = 2, max = len - 1; i < max; i++) {
    a = points[i]
    b = points[i + 1]
    result += `${((a[0] + b[0]) / 2).toFixed(2)},${((a[1] + b[1]) / 2).toFixed(2)} `
  }
  if (closed) result += 'Z'
  return result
}

// A4 比例纸：794×1123（96dpi），与后端空页默认值一致
export const INK_PAGE_W = 794
export const INK_PAGE_H = 1123
export const INK_PAPER_BG = '#f5efe2'

// 笔色：墨黑 / 铜棕 / 朱红
export const INK_COLORS = [
  { name: '墨黑', value: '#2b2620' },
  { name: '铜棕', value: '#9a6a35' },
  { name: '朱红', value: '#b4442c' },
]
// 线宽：以 794 宽页面为基准的像素值
export const INK_WIDTHS = [
  { name: '细', value: 2 },
  { name: '中', value: 3.5 },
  { name: '粗', value: 5 },
]

export function emptyInk() {
  return { version: 1, w: INK_PAGE_W, h: INK_PAGE_H, strokes: [] }
}

// ── Douglas-Peucker 抽稀（归一化坐标；tolerance 约 0.004 ≈ 794 宽下 3px）──
export function simplifyPoints(points, tolerance = 0.004) {
  if (!points || points.length <= 2) return points ? points.slice() : []
  const sqTol = tolerance * tolerance
  const keep = new Uint8Array(points.length)
  keep[0] = 1
  keep[points.length - 1] = 1
  const stack = [[0, points.length - 1]]
  const dist2 = (p, a, b) => {
    const dx = b[0] - a[0]
    const dy = b[1] - a[1]
    if (dx === 0 && dy === 0) {
      const ddx = p[0] - a[0]
      const ddy = p[1] - a[1]
      return ddx * ddx + ddy * ddy
    }
    const t = ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / (dx * dx + dy * dy)
    const tt = Math.max(0, Math.min(1, t))
    const cx = a[0] + tt * dx - p[0]
    const cy = a[1] + tt * dy - p[1]
    return cx * cx + cy * cy
  }
  while (stack.length) {
    const [first, last] = stack.pop()
    let maxD = 0
    let idx = -1
    for (let i = first + 1; i < last; i++) {
      const d = dist2(points[i], points[first], points[last])
      if (d > maxD) { maxD = d; idx = i }
    }
    if (maxD > sqTol && idx > 0) {
      keep[idx] = 1
      stack.push([first, idx], [idx, last])
    }
  }
  const out = []
  for (let i = 0; i < points.length; i++) if (keep[i]) out.push(points[i])
  return out
}

// ── 单笔画 → SVG path 字符串（px 坐标空间）──
export function strokeToPath(stroke, pxW, pxH) {
  const pts = (stroke.points || []).map((p) => [p[0] * pxW, p[1] * pxH, p[2]])
  if (pts.length < 2) {
    // 单点：画一个小圆点（否则点按下去不留痕）
    if (pts.length === 1) {
      const r = (stroke.width * pxW) / INK_PAGE_W / 2
      const [x, y] = pts[0]
      return `M ${x - r} ${y} a ${r} ${r} 0 1 0 ${r * 2} 0 a ${r} ${r} 0 1 0 ${-r * 2} 0`
    }
    return ''
  }
  const outline = getStroke(pts, {
    size: (stroke.width * pxW) / INK_PAGE_W,
    thinning: 0.55,
    smoothing: 0.5,
    streamline: 0.5,
    simulatePressure: stroke.sim !== false,
    last: true,
  })
  return getSvgPathFromStroke(outline)
}

// ── 把整页墨迹画到 canvas（2d，含暖纸底）──
export function renderInkToCanvas(canvas, inkData, opts = {}) {
  const ctx = canvas.getContext('2d')
  const w = canvas.width
  const h = canvas.height
  ctx.clearRect(0, 0, w, h)
  ctx.fillStyle = opts.bg || INK_PAPER_BG
  ctx.fillRect(0, 0, w, h)
  const strokes = (inkData && inkData.strokes) || []
  for (const s of strokes) {
    if (s.deleted) continue
    const d = strokeToPath(s, w, h)
    if (!d) continue
    ctx.fillStyle = s.color || '#2b2620'
    ctx.fill(new Path2D(d))
  }
  return ctx
}

// ── 整页导出 PNG dataURL（供 OCR 用；宽默认 1024）──
export function inkToDataURL(inkData, pxW = 1024) {
  const pxH = Math.round((pxW * INK_PAGE_H) / INK_PAGE_W)
  const c = document.createElement('canvas')
  c.width = pxW
  c.height = pxH
  renderInkToCanvas(c, inkData)
  return c.toDataURL('image/png')
}

// ── 橡皮命中：点到笔画任一线段的距离 < 橡皮半径 + 线宽一半 ──
export function strokeHit(stroke, nx, ny, radiusPx, pxW, pxH) {
  const pts = stroke.points || []
  if (!pts.length) return false
  const r = radiusPx + ((stroke.width * pxW) / INK_PAGE_W) / 2
  const r2 = r * r
  const x = nx * pxW
  const y = ny * pxH
  const segD2 = (px, py, ax, ay, bx, by) => {
    const dx = bx - ax
    const dy = by - ay
    const len2 = dx * dx + dy * dy
    let t = 0
    if (len2 > 0) t = Math.max(0, Math.min(1, ((px - ax) * dx + (py - ay) * dy) / len2))
    const cx = ax + t * dx - px
    const cy = ay + t * dy - py
    return cx * cx + cy * cy
  }
  for (let i = 0; i < pts.length; i++) {
    const ax = pts[i][0] * pxW
    const ay = pts[i][1] * pxH
    if (i === 0) {
      const ddx = x - ax
      const ddy = y - ay
      if (ddx * ddx + ddy * ddy <= r2) return true
    } else {
      const bx = pts[i - 1][0] * pxW
      const by = pts[i - 1][1] * pxH
      if (segD2(x, y, bx, by, ax, ay) <= r2) return true
    }
  }
  return false
}
