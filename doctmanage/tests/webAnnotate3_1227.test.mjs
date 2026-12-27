// 2026-12-27 网页阅读新建高亮/下划线/文字批注 + 书签印章锚定 + ink 草稿墨迹只读
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'
import { buildSelectionAnnotation, decodeZyik, inkDraftMetas, planInkRender } from '../src/utils/webAnnotate.js'
import { marginNotesFromRows } from '../src/utils/webReader.js'

const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
const reader = () => read('src/views/NoteReader.vue')

test('选区新建 payload：高亮/下划线/页边注走既有批注接口口径，锚点不进正文', () => {
  const hl = buildSelectionAnnotation('highlight', '  重要的一句  ', '', 0.42)
  assert.equal(hl.kind, 'note')
  assert.equal(hl.ann_type, 'highlight')
  assert.equal(hl.sel_text, '重要的一句')
  assert.equal(hl.ann_data.progress, 0.42)
  assert.equal(hl.ann_data.anchor_text, '重要的一句')
  const mn = buildSelectionAnnotation('margin-note', '锚句', '我的想法', 2)
  assert.equal(mn.note_text, '我的想法')
  assert.equal(mn.ann_data.progress, 1, 'progress 钳到 0..1')
  assert.equal(buildSelectionAnnotation('underline', 'x'.repeat(900), '', 0).sel_text.length, 500, 'sel_text 不超后端 500')
  assert.equal(buildSelectionAnnotation('doodle', 'abc', '', 0), null, '未知类型不建')
  assert.equal(buildSelectionAnnotation('highlight', '   ', '', 0), null, '空选区不建')
})

test('页边注行带印章横向位置 stamp_x，书签能锚定到正文相对位置', () => {
  const list = marginNotesFromRows([
    { id: 1, kind: 'bookmark', note_text: '心得', sel_text: '锚', ann_data: { progress: 0.3, stamp_x: 0.8 } },
    { id: 2, kind: 'note', ann_type: 'highlight', sel_text: '话', ann_data: '{"progress":0.5,"stamp_x":9}' },
  ])
  assert.equal(list[0].stampX, 0.8)
  assert.equal(list[1].stampX, 1, 'stamp_x 钳到 0..1')
})

function zyikV2(strokes) {
  // 照 Flutter ink_binary.dart ZYIK v2 拼：magic+版本+条数，每条 33 字节头+每点 20 字节
  let size = 9
  for (const s of strokes) size += 33 + s.points.length * 20
  const buf = new ArrayBuffer(size)
  const dv = new DataView(buf)
  const u8 = new Uint8Array(buf)
  u8.set([0x5a, 0x59, 0x49, 0x4b, 2])
  dv.setUint32(5, strokes.length, true)
  let o = 9
  for (const s of strokes) {
    dv.setUint8(o, s.tool); o += 1
    dv.setUint32(o, s.argb >>> 0, true); o += 4
    dv.setFloat32(o, s.width, true); o += 4
    dv.setUint32(o, s.page, true); o += 4
    dv.setUint32(o, s.points.length, true); o += 4
    const xs = s.points.map(p => p[0]), ys = s.points.map(p => p[1])
    const x0 = Math.min(...xs), y0 = Math.min(...ys)
    const w = Math.max(...xs) - x0, h = Math.max(...ys) - y0
    dv.setFloat32(o, x0, true); dv.setFloat32(o + 4, y0, true)
    dv.setFloat32(o + 8, w, true); dv.setFloat32(o + 12, h, true); o += 16
    for (const p of s.points) {
      dv.setFloat32(o, w ? (p[0] - x0) / w : 0, true)
      dv.setFloat32(o + 4, h ? (p[1] - y0) / h : 0, true)
      dv.setFloat32(o + 8, 0.5, true); dv.setFloat32(o + 12, 0, true)
      dv.setUint32(o + 16, 0, true); o += 20
    }
  }
  return buf
}

test('ZYIK v2 解码：坐标还原、橡皮不画、坏数据明说不装空', () => {
  const buf = zyikV2([
    { tool: 0, argb: 0xff2b2620, width: 3, page: 0, points: [[10, 20], [110, 220]] },
    { tool: 2, argb: 0xff000000, width: 8, page: 0, points: [[0, 0], [5, 5]] },
    { tool: 1, argb: 0x80ffd93d, width: 12, page: 1, points: [[0, 0], [50, 0]] },
  ])
  const strokes = decodeZyik(buf)
  assert.equal(strokes.length, 2, '橡皮笔画不渲染')
  assert.ok(Math.abs(strokes[0].points[1][0] - 110) < 0.01)
  assert.ok(Math.abs(strokes[0].points[1][1] - 220) < 0.01)
  assert.equal(strokes[0].color, '#2b2620')
  assert.equal(strokes[1].page, 1)
  assert.throws(() => decodeZyik(new ArrayBuffer(4)), /墨迹/)
  assert.throws(() => decodeZyik(new TextEncoder().encode('not-zyik-data').buffer), /墨迹/)
})

test('ink 草稿只认 reader-draft- 前缀；大笔画抽稀并明说', () => {
  const metas = inkDraftMetas({ ok: true, data: { items: [
    { id: 1, block_id: 'reader-draft-111', canvas_w: 794, canvas_h: 1123 },
    { id: 2, block_id: 'ink-block-abc' },
    { id: 3, block_id: 'paper:9:1' },
  ] } })
  assert.deepEqual(metas.map(m => m.id), [1])
  assert.deepEqual(inkDraftMetas(null), [])
  const many = []
  for (let i = 0; i < 50; i++) {
    const pts = []
    for (let j = 0; j < 4000; j++) pts.push([j % 700, (j * 7) % 1000])
    many.push({ tool: 0, color: '#2b2620', alpha: 1, width: 3, page: 0, points: pts })
  }
  const plan = planInkRender(many, 794, 1123, 20000)
  assert.equal(plan.totalStrokes, 50)
  assert.equal(plan.thinned, true, '超上限要抽稀并明说')
  const drawn = plan.pages[0].strokes.reduce((a, s) => a + s.points.length, 0)
  assert.ok(drawn <= 20000 + 50, `抽稀后点数 ${drawn} 不超上限太多`)
  assert.equal(plan.pages[0].viewW, 794)
})

test('阅读页：选区工具栏能新建（仅自己笔记）、保存失败明说、自己的可改删他人的只读', () => {
  const s = reader()
  assert.ok(s.includes('createSelectionAnn'), '选区新建高亮/下划线/批注要有入口')
  assert.ok(s.includes('isMine'), '只有自己笔记给新建入口（与 App 笔只对自己文章一致）')
  assert.ok(/api\.post\('\/notes\/' \+ docId\.value \+ '\/annotations'/.test(s), '走既有批注接口')
  assert.ok(s.includes('没存上'), '保存失败明说不假成功')
  assert.ok(s.includes('editMarginNote') && s.includes('delMarginNote'), '自己的页边注可改删')
  assert.ok(s.includes('applyAnnMarks'), '高亮/下划线要标回正文锚点')
  assert.ok(s.includes('mn-stamp'), '书签印章锚定正文相对位置')
})

test('阅读页：ink 草稿墨迹只读区（暖纸垫底、失败明说、抽稀明说）', () => {
  const s = reader()
  assert.ok(s.includes('loadInkDrafts'), '要拉 ink 草稿')
  assert.ok(s.includes('/inks?note_id='), '走统一墨迹列表接口')
  assert.ok(s.includes('/strokes'), '取笔画本体')
  assert.ok(s.includes('ink-draft'), '草稿只读区渲染')
  assert.ok(s.includes('手写草稿没加载出来'), '失败明说不摆假空')
  assert.ok(s.includes('抽稀'), '大笔画抽稀明说')
})
