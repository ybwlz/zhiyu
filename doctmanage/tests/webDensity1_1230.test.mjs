// 网页密度专项一（2026-12-30，yao 定：页面套页面、大按钮大列表大文字、滑动区太小）：
// ①AI 出题分步：先选范围（笔记/主题+搜索范围），点「下一步」再选题型/数量/难度/补充，
//   没选好不许进下一步并说清差什么；第二步能回上一步改，选的都保留
// ②任务中心/导出选篇收密度：行高字号收紧、选篇滑动区放大、说明缩成一句人话，
//   底部只留主动作（加入导出队列钉底），清空记录挪到队列标题行
// ③导出「全选看到的」只增不减（搜一批勾一批换词不丢），全勾后可只取消看到的
// ④toast 视觉中心（不贴顶不沉底），确认框居中小框
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'

const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
const q = read('src/views/Questions.vue')
const tc = read('src/views/TaskCenter.vue')
const app = read('src/App.vue')

test('AI 出题分步：第一步只选范围，第二步才选题型数量', () => {
  assert.ok(q.includes('genStep'), '要有出题步骤状态')
  assert.match(q, /第 1 步 · 选范围/, '步骤指示说人话')
  assert.match(q, /第 2 步 · 定题型和数量/, '步骤指示说人话')
  // 题型/数量只在第二步出现，范围只在第一步出现
  assert.match(q, /v-if="genStep === 1"[\s\S]*?选笔记/, '第一步选笔记')
  assert.match(q, /v-if="genStep === 2"[\s\S]*?题型（可多选/, '第二步选题型')
  assert.match(q, /v-if="genStep === 2"[\s\S]*?出几道/, '第二步选数量')
  assert.ok(q.includes('下一步'), '第一步底部是下一步')
  assert.ok(q.includes('上一步'), '第二步能回去改')
})

test('AI 出题分步：没选好进不了下一步，差什么说清', () => {
  assert.ok(q.includes('genStep1Ready'), '第一步就绪判断')
  assert.match(q, /:disabled="!genStep1Ready"[^>]*@click="genStep = 2"|@click="genStep = 2"[^>]*:disabled="!genStep1Ready"/, '没选好下一步禁用')
  assert.ok(q.includes('先选至少一篇笔记，再点下一步'), '差什么说清')
  assert.ok(q.includes('先写个主题，再点下一步'), '差什么说清')
})

test('AI 出题收密度：选篇滑动区放大、行收紧', () => {
  assert.doesNotMatch(q, /\.note-pick \{[^}]*max-height: 300px/, '滑动区不许还卡在 300px')
  assert.match(q, /\.note-pick \{[^}]*max-height: min\(/, '滑动区随屏高放大')
  assert.doesNotMatch(q, /\.form-col \.note-row \{[^}]*padding: 9px/, '选篇行高收紧')
})

test('任务中心收密度：说明一句人话、行收紧、滑动区放大', () => {
  // 长说明段落清掉
  assert.ok(!tc.includes('私密笔记只有自己能导，公开笔记按作者开放下载口径'), '导出长说明删')
  assert.ok(!tc.includes('也可以选 .zip 压缩包整包导入（不超过 50MB、一包最多 200 个文件，包里相对引用的图片会跟随）'), '导入长说明删')
  assert.ok(!tc.includes('生成的东西先待确认，点确认才进题库/牌组，不会自动入库'), '流水线长说明删')
  assert.doesNotMatch(tc, /\.pick-list\{max-height:260px/, '选篇滑动区放大')
  assert.match(tc, /\.pick-list\{[^}]*max-height:min\(/, '滑动区随屏高放大')
  assert.doesNotMatch(tc, /\.pick-row\{[^}]*padding:9px/, '选篇行收紧')
  assert.doesNotMatch(tc, /\.row\{[^}]*padding:12px/, '任务行收紧')
})

test('任务中心底部只留主动作：加入导出队列钉底，清空记录不在页底堆', () => {
  assert.match(tc, /class="export-bar"[\s\S]{0,400}?加入导出队列/, '主动作钉底栏')
  assert.match(tc, /\.export-bar\{[^}]*position:sticky/, '钉底')
  // 清空记录挪到队列标题行，不在页底单独堆一个按钮
  assert.doesNotMatch(tc, /<button v-if="tasks\.length" class="btn" style="margin-top:12px" @click="clearTasks">/, '页底不堆清空记录')
  assert.match(tc, /导入导出队列[\s\S]{0,200}?clearTasks/, '清空记录在队列标题行')
})

test('导出全选看到的：只增不减，可只取消看到的', () => {
  assert.doesNotMatch(tc, /function selectVisible\(\)\{picked\.value=new Set\(filteredDocs/, '不许整表替换勾选')
  assert.ok(tc.includes('seenAllPicked'), '看到的全勾状态')
  assert.ok(tc.includes('取消全选看到的'), '全勾后按钮变取消')
})

test('toast 视觉中心、确认框居中', () => {
  assert.match(app, /\.el-message\.zhiyu-toast \{\s*\n\s*top: 50% !important;/, 'toast 在视觉中心不贴边')
  assert.match(app, /\.el-message-box\.zhiyu-confirm \{/, '确认框小框样式在')
})
