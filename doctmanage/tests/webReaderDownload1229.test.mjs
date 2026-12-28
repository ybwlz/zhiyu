// 阅读页下载开关一致性：作者关下载后，非作者不该看到点了才 403 的
// 下载/附件预览/下载附件按钮；作者与管理员不受限（与后端同一口径）。
import assert from 'node:assert'
import { canDownloadDoc } from '../src/utils/webReader.js'

const closed = { downloadable: 0, user_id: 7 }
const open = { downloadable: 1, user_id: 7 }
assert.equal(canDownloadDoc(open, null), true, '开放下载：游客也可（登录门另算）')
assert.equal(canDownloadDoc({ user_id: 7 }, null), true, '旧数据无字段按开放')
assert.equal(canDownloadDoc(closed, null), false, '关下载：游客不行')
assert.equal(canDownloadDoc(closed, { id: 9 }), false, '关下载：非作者不行')
assert.equal(canDownloadDoc(closed, { id: 7 }), true, '关下载：作者行')
assert.equal(canDownloadDoc(closed, { id: 1, role: 'admin' }), true, '关下载：管理员行')
assert.equal(canDownloadDoc(null, { id: 7 }), false, '无文档不行')
console.log('webReaderDownload1229 ok')
