// 2026-12-27 网页阅读批注走查：页边注显示/贴图地址/失败明说/评论点赞/防连点/关注
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'
import { annImgSrc, marginNotesFromRows } from '../src/utils/webReader.js'

const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
const reader = () => read('src/views/NoteReader.vue')

test('批注贴图地址：后端已给签名 /uploads/… 不能再拼一层', () => {
  assert.equal(annImgSrc('/uploads/attachments/a.png?exp=1&sig=x'), '/uploads/attachments/a.png?exp=1&sig=x')
  assert.equal(annImgSrc('attachments/a.png'), '/uploads/attachments/a.png')
  assert.equal(annImgSrc('/attachments/a.png'), '/uploads/attachments/a.png')
  assert.equal(annImgSrc('https://example.com/a.png'), 'https://example.com/a.png')
  assert.equal(annImgSrc(''), '')
  const ann = read('src/utils/annotation.js')
  assert.ok(ann.includes('annImgSrc'), 'annotation.js 要用统一地址函数，不能手拼 /uploads/')
})

test('App 页边注（书签/高亮/下划线/页边注/贴图）在网页列得出，段落批注与涂鸦不重复列', () => {
  const rows = [
    { id: 1, kind: 'note', note_text: '段落批注' },
    { id: 2, kind: 'doodle', strokes: [{}] },
    { id: 3, kind: 'bookmark', note_text: '心得', sel_text: '锚点段', ann_data: { progress: 0.5 } },
    { id: 4, kind: 'note', ann_type: 'highlight', sel_text: '被高亮的话', note_text: '' },
    { id: 5, kind: 'note', ann_type: 'underline', sel_text: '下划线话' },
    { id: 6, kind: 'note', ann_type: 'margin-note', sel_text: '锚', note_text: '页边的话' },
    { id: 7, kind: 'image', img_path: '/uploads/attachments/x.png?exp=1&sig=y' },
    { id: 8, kind: 'bookmark', note_text: '', sel_text: '', ann_data: '{"progress":0.25}' },
  ]
  const list = marginNotesFromRows(rows)
  assert.deepEqual(list.map(x => x.id), [3, 4, 5, 6, 7, 8])
  assert.equal(list[0].label, '书签')
  assert.equal(list[0].progress, 0.5)
  assert.equal(list[1].label, '高亮')
  assert.equal(list[2].label, '下划线')
  assert.equal(list[3].label, '页边注')
  assert.equal(list[5].progress, 0.25, 'ann_data 是 JSON 字符串也要解')
  assert.deepEqual(marginNotesFromRows(null), [])
  const s = reader()
  assert.ok(s.includes('marginNotes') && s.includes('页边注'), '阅读页要渲染页边注区')
})

test('批注/评论/正文拉取失败明说可重试，不装空、不白屏', () => {
  const s = reader()
  assert.ok(s.includes('annError') && s.includes('loadAnnData'), '批注拉取失败要有错误态+重试')
  assert.ok(s.includes('commentsError'), '评论拉取失败要有错误态，不能装没评论')
  assert.ok(s.includes('loadError'), '正文拉取失败（非404）要有重试态，不能 doc=null 硬渲染白屏')
  assert.ok(!s.includes("catch (e) { /* 忽略 */ }\n}\n// 保险"), 'loadAnnData 不能再静默吞错')
  const db = read('src/components/DoodleBall.vue')
  assert.ok(db.includes('loadError'), '墨迹拉取失败要明说，不能装没有手绘')
})

test('评论点赞有入口、防连点、失败回滚；发表防连点；回复不吞已打的字', () => {
  const s = reader()
  assert.ok(s.includes('/like') && s.includes('toggleCommentLike'), '评论点赞要接后端已有接口')
  assert.ok(s.includes('likes_count') && s.includes('liked_by_me'), '点赞数与我的状态要显示')
  assert.ok(/const sendComment[\s\S]{0,200}if \(busy\.value\) return/.test(s), '发表连点不能发两条')
  assert.ok(!/const startReply[\s\S]{0,200}commentText\.value = ''/.test(s), '点回复不能把已打的字清掉')
})

test('点赞/收藏/转发/关注防连点，转发已转发过要同步状态', () => {
  const s = reader()
  assert.ok(s.includes('interactBusy'), '互动按钮要有防连点')
  assert.ok(s.includes('already_shared'), '转发 409 要同步成已转发，不能只报错')
  assert.ok(s.includes('/follows/toggle') && s.includes('is_following'), '阅读页作者卡要有关注/取关')
})

test('删批注先存正文再删记录、要确认；图片失败给重试不直接消失', () => {
  const s = reader()
  const del = s.slice(s.indexOf('const onDelAnn'), s.indexOf('// 批注记录加载'))
  assert.ok(del.indexOf("api.put('/docs/'") < del.indexOf("api.delete('/annotations/'"),
    '先 PUT 正文成功再删批注记录，顺序反了失败会丢数据')
  assert.ok(s.includes('annDelOpen'), '右键删批注要有确认，不能一点就删')
  assert.ok(/loading\.value = false\s+await nextTick\(\)[\s\S]{0,300}loadAnnData\(\)/.test(s), '正文上屏后要再绑批注，否则批注框不展开不填字')
  assert.ok(s.includes('img-retry') || s.includes('图片加载失败'), '正文图片失败要留重试入口')
})

test('后端：评论回复的父评论必须属于同一篇；私密笔记批注对非作者不确认存在', () => {
  const notes = read('../backend/routes/notes_routes.py')
  assert.ok(notes.includes('parent_id') && notes.includes('回复的评论不存在'),
    'parent_id 要校验属于本篇，不能跨篇挂回复')
  const ann = read('../backend/routes/annotation_routes.py')
  assert.ok(ann.includes("if not is_author:\n                    return jsonify({'error': 'not_found'}), 404")
    || ann.includes('私密笔记非作者'), '私密批注非作者应 404')
})
