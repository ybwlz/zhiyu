// 网页阅读批注纯逻辑（供单测）：选区新建 payload / ZYIK 墨迹解码 / 草稿渲染计划。
// 口径与 App 一致：高亮/下划线/页边注是依附正文的页边注，存 note_annotations
// （kind=note + ann_type + sel_text 锚点），绝不写进正文 Markdown 源码；
// 只有笔记作者能建（后端 POST 同一道门，App 的笔也只对自己文章出现）。
// 手写草稿是 ink_strokes 里 block_id 带 reader-draft- 前缀的记录，网页只读渲染。

export const SELECTION_ANN_TYPES = ['highlight', 'underline', 'margin-note']

const clamp01 = (v) => {
  const n = Number(v)
  return Number.isFinite(n) ? Math.min(1, Math.max(0, n)) : 0
}

/** 选区新建批注 payload；类型不对/选区空返回 null（调用方明说，不发请求）。 */
export function buildSelectionAnnotation(type, selText, noteText, progress) {
  if (!SELECTION_ANN_TYPES.includes(type)) return null
  const sel = String(selText || '').trim().slice(0, 500)
  if (!sel) return null
  return {
    kind: 'note',
    ann_type: type,
    sel_text: sel,
    note_text: String(noteText || '').slice(0, 2000),
    ann_data: { progress: clamp01(progress), anchor_text: sel },
  }
}

/**
 * ZYIK v1/v2 笔画本体解码（格式见 Flutter lib/editor/ink_binary.dart，
 * 后端 export_ink.decode_zyik 同口径）。坏数据抛错，调用方明说，不装空。
 * 返回 [{tool, color, alpha, width, page, points:[[x,y],...]}]，橡皮不画。
 */
export function decodeZyik(buf) {
  const u8 = buf instanceof Uint8Array ? buf : new Uint8Array(buf || [])
  if (u8.length < 9 || u8[0] !== 0x5a || u8[1] !== 0x59 || u8[2] !== 0x49 || u8[3] !== 0x4b) {
    throw new Error('墨迹数据读不出来')
  }
  const version = u8[4]
  if (version !== 1 && version !== 2) throw new Error('墨迹数据版本不支持')
  const dv = new DataView(u8.buffer, u8.byteOffset, u8.byteLength)
  const count = dv.getUint32(5, true)
  let o = 9
  const strokes = []
  try {
    for (let i = 0; i < count; i++) {
      const tool = dv.getUint8(o); o += 1
      const argb = dv.getUint32(o, true); o += 4
      const width = dv.getFloat32(o, true); o += 4
      const page = dv.getUint32(o, true); o += 4
      const n = dv.getUint32(o, true); o += 4
      let x0 = 0, y0 = 0, w = 0, h = 0
      if (version === 2) {
        x0 = dv.getFloat32(o, true); y0 = dv.getFloat32(o + 4, true)
        w = dv.getFloat32(o + 8, true); h = dv.getFloat32(o + 12, true)
        o += 16
      }
      const points = []
      for (let j = 0; j < n; j++) {
        if (version === 2) {
          const nx = dv.getFloat32(o, true), ny = dv.getFloat32(o + 4, true)
          o += 20
          points.push([x0 + nx * w, y0 + ny * h])
        } else {
          const x = dv.getFloat32(o, true), y = dv.getFloat32(o + 4, true)
          o += 12
          points.push([x, y])
        }
      }
      if (!points.length || tool === 2) continue // 橡皮不落笔画，混进来也不画
      let alpha = ((argb >>> 24) & 0xff) / 255
      if (tool === 1) alpha *= 0.35 // 荧光笔
      strokes.push({
        tool, width: Math.max(0.5, width || 2), page,
        color: '#' + (argb & 0xffffff).toString(16).padStart(6, '0'),
        alpha: alpha > 0 ? alpha : 1,
        points,
      })
    }
  } catch (e) {
    throw new Error('墨迹数据读不出来')
  }
  return strokes
}

/** GET /api/inks?note_id= 响应 {ok,data:{items}} → 只留阅读草稿（reader-draft- 前缀）。 */
export function inkDraftMetas(data) {
  const inner = data && data.data && typeof data.data === 'object' ? data.data : data
  const items = inner && Array.isArray(inner.items) ? inner.items : []
  return items.filter(m => m && String(m.block_id || '').startsWith('reader-draft-'))
}

/**
 * 草稿渲染计划：按页分组、坐标系取画布尺寸（缺失按笔画包围盒），
 * 总点数超上限时等距抽稀并标 thinned（界面明说，不卡死页面）。
 */
export function planInkRender(strokes, canvasW, canvasH, maxPoints = 60000) {
  const list = Array.isArray(strokes) ? strokes : []
  const totalPoints = list.reduce((a, s) => a + (s.points ? s.points.length : 0), 0)
  const step = totalPoints > maxPoints ? Math.ceil(totalPoints / maxPoints) : 1
  const byPage = new Map()
  for (const s of list) {
    const page = s.page || 0
    if (!byPage.has(page)) byPage.set(page, [])
    let pts = s.points || []
    if (step > 1 && pts.length > 2) {
      const thin = []
      for (let i = 0; i < pts.length; i += step) thin.push(pts[i])
      if (thin[thin.length - 1] !== pts[pts.length - 1]) thin.push(pts[pts.length - 1])
      pts = thin
    }
    byPage.get(page).push({ ...s, points: pts })
  }
  const pages = [...byPage.keys()].sort((a, b) => a - b).map(page => {
    const ss = byPage.get(page)
    let viewW = canvasW > 0 ? canvasW : 0
    let viewH = canvasH > 0 ? canvasH : 0
    let minX = 0, minY = 0
    if (!viewW || !viewH) {
      let maxX = 0, maxY = 0
      minX = Infinity; minY = Infinity
      for (const s of ss) for (const p of s.points) {
        if (p[0] < minX) minX = p[0]
        if (p[1] < minY) minY = p[1]
        if (p[0] > maxX) maxX = p[0]
        if (p[1] > maxY) maxY = p[1]
      }
      if (!Number.isFinite(minX)) { minX = 0; minY = 0; maxX = 794; maxY = 1123 }
      const pad = 16
      minX -= pad; minY -= pad
      viewW = Math.max(1, maxX - minX + pad)
      viewH = Math.max(1, maxY - minY + pad)
    }
    return { page, strokes: ss, viewW, viewH, minX, minY }
  })
  return { pages, totalStrokes: list.length, totalPoints, thinned: step > 1 }
}

/**
 * 锚点文字在渲染后文本节点序列里定位（跨行内格式：加粗/链接/代码
 * 会把一句话拆成多个文本节点，旧实现只在单个节点里找，跨格式的
 * 高亮/下划线/批注永远标不上）。
 * nodeTexts: (string|null)[]，null = 段落分隔（选区跨段带换行）。
 * 空白口径：连续空白（空格/换行）折成一个空格再比，选区 toString
 * 与渲染文本的空白差异不影响定位；段落分隔处没有空白就不许硬连
 * （锚点里没有空白、原文隔着段落，不算命中）。
 * 返回 [{node, start, end}]（原节点内偏移，调用方逐段包标记），
 * 锚不到返回 null，调用方明说，不装成功。
 */
export function findAnchorSegments(nodeTexts, anchor) {
  const needleRaw = String(anchor || '')
  if (!needleRaw.trim() || !Array.isArray(nodeTexts) || !nodeTexts.length) return null
  // 拼 haystack 并记每个字符的来源 (node, offset)；null 分隔贡献 '\n'
  let hay = ''
  const origin = [] // [nodeIndex, offsetInNode]，分隔符为 [-1, 0]
  nodeTexts.forEach((t, ni) => {
    if (t === null || t === undefined) { hay += '\n'; origin.push([-1, 0]); return }
    const s = String(t)
    for (let i = 0; i < s.length; i++) { hay += s[i]; origin.push([ni, i]) }
  })
  // 空白折叠：hay/needle 同口径，映射回原下标
  const fold = (s) => {
    let out = ''
    const map = []
    let inWs = false
    for (let i = 0; i < s.length; i++) {
      if (/\s/.test(s[i])) {
        if (!inWs) { out += ' '; map.push(i); inWs = true }
      } else { out += s[i]; map.push(i); inWs = false }
    }
    return { out, map }
  }
  const h = fold(hay)
  const n = fold(needleRaw.trim())
  if (!n.out) return null
  const at = h.out.indexOf(n.out)
  if (at < 0) return null
  const from = h.map[at]
  const to = h.map[at + n.out.length - 1] // 含
  const segs = []
  for (let i = from; i <= to; i++) {
    const [ni, off] = origin[i]
    if (ni < 0) continue // 段落分隔本身不包标记
    const last = segs[segs.length - 1]
    if (last && last.node === ni && last.end === off) last.end = off + 1
    else segs.push({ node: ni, start: off, end: off + 1 })
  }
  return segs.length ? segs : null
}
