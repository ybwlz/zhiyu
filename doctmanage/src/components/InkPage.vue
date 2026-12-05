<script setup>
// 手写页（P2-25）：一页暖纸，Pointer Events 采集 + Perfect Freehand 渲染。
// 笔画以归一化点列存父组件（v-model），本组件只负责交互与绘制。
import { ref, watch, onMounted, onBeforeUnmount, nextTick } from 'vue'
import {
  INK_PAGE_W, INK_PAGE_H, INK_PAPER_BG, INK_COLORS, INK_WIDTHS,
  simplifyPoints, strokeToPath, renderInkToCanvas, inkToDataURL, strokeHit,
} from '@/utils/ink.js'
import AppIcon from '@/design/AppIcon.vue'

const props = defineProps({
  modelValue: { type: Object, required: true },
  pageNo: { type: Number, required: true },
  readonly: { type: Boolean, default: false },
})
const emit = defineEmits(['update:modelValue', 'change'])

const wrapRef = ref(null)
const canvasRef = ref(null)
const tool = ref('pen') // pen | eraser
const color = ref(INK_COLORS[1].value) // 默认铜棕
const width = ref(INK_WIDTHS[1].value)
const drawing = ref(false)
const erasing = ref(false)

let strokes = ref(JSON.parse(JSON.stringify(props.modelValue?.strokes || [])))
let current = null // 正在画的一笔 { tool, color, width, sim, points }
let undoStack = []
let redoStack = []
let dpr = 1
let ro = null

const canUndo = ref(false)
const canRedo = ref(false)

watch(() => props.modelValue, (v) => {
  // 外部替换整页数据时（如刚加载 / OCR 后）同步内部副本
  if (!drawing.value && !erasing.value) {
    strokes.value = JSON.parse(JSON.stringify(v?.strokes || []))
    redraw()
  }
}, { deep: true })

function pushUndo() {
  undoStack.push(JSON.stringify(strokes.value))
  if (undoStack.length > 50) undoStack.shift()
  redoStack = []
  syncUndoBtns()
}
function syncUndoBtns() {
  canUndo.value = undoStack.length > 0
  canRedo.value = redoStack.length > 0
}
function undo() {
  if (!undoStack.length) return
  redoStack.push(JSON.stringify(strokes.value))
  strokes.value = JSON.parse(undoStack.pop())
  syncUndoBtns()
  commit()
}
function redo() {
  if (!redoStack.length) return
  undoStack.push(JSON.stringify(strokes.value))
  strokes.value = JSON.parse(redoStack.pop())
  syncUndoBtns()
  commit()
}
function commit() {
  emit('update:modelValue', { version: 1, w: INK_PAGE_W, h: INK_PAGE_H, strokes: strokes.value })
  emit('change')
  redraw()
}

// ── 画布尺寸：跟随容器宽，A4 比例；dpr 上限 2 ──
function fitCanvas() {
  const wrap = wrapRef.value
  const canvas = canvasRef.value
  if (!wrap || !canvas) return
  dpr = Math.min(window.devicePixelRatio || 1, 2)
  const cw = wrap.clientWidth
  const ch = Math.round((cw * INK_PAGE_H) / INK_PAGE_W)
  canvas.width = Math.round(cw * dpr)
  canvas.height = Math.round(ch * dpr)
  canvas.style.height = ch + 'px'
  redraw()
}
function redraw() {
  const canvas = canvasRef.value
  if (!canvas) return
  // renderInkToCanvas 用 canvas 像素尺寸画；当前笔单独画在最上层
  renderInkToCanvas(canvas, { strokes: strokes.value })
  if (current && current.points.length) {
    const ctx = canvas.getContext('2d')
    const d = strokeToPath(current, canvas.width, canvas.height)
    if (d) {
      ctx.fillStyle = current.color
      ctx.fill(new Path2D(d))
    }
  }
}

function toNorm(e) {
  const r = canvasRef.value.getBoundingClientRect()
  return [
    Math.max(0, Math.min(1, (e.clientX - r.left) / r.width)),
    Math.max(0, Math.min(1, (e.clientY - r.top) / r.height)),
  ]
}
function pressureOf(e) {
  // 笔：用真实压感；鼠标/手指：pressure 常为 0.5 或 0，交给 simulatePressure 模拟
  if (e.pointerType === 'pen') return Math.max(0.2, Math.min(1, e.pressure || 0.5))
  return 0.5
}

function onDown(e) {
  if (props.readonly) return
  e.preventDefault()
  canvasRef.value.setPointerCapture(e.pointerId)
  const [nx, ny] = toNorm(e)
  if (tool.value === 'eraser') {
    erasing.value = true
    pushUndo()
    eraseAt(nx, ny)
    return
  }
  drawing.value = true
  current = {
    tool: 'pen',
    color: color.value,
    width: width.value,
    sim: e.pointerType !== 'pen',
    points: [[nx, ny, pressureOf(e)]],
  }
  redraw()
}
function onMove(e) {
  if (props.readonly) return
  const [nx, ny] = toNorm(e)
  if (erasing.value) {
    eraseAt(nx, ny)
    return
  }
  if (!drawing.value || !current) return
  e.preventDefault()
  const pts = current.points
  const last = pts[pts.length - 1]
  // 过近的点直接丢弃（1.5px），省体积
  const dx = (nx - last[0]) * canvasRef.value.width
  const dy = (ny - last[1]) * canvasRef.value.height
  if (dx * dx + dy * dy < 2.25) return
  pts.push([nx, ny, pressureOf(e)])
  redraw()
}
function onUp(e) {
  if (props.readonly) return
  if (erasing.value) {
    erasing.value = false
    commit()
    return
  }
  if (!drawing.value || !current) return
  drawing.value = false
  if (current.points.length >= 2) {
    pushUndo()
    current.points = simplifyPoints(current.points)
    strokes.value = [...strokes.value, current]
    commit()
  } else {
    redraw()
  }
  current = null
}

function eraseAt(nx, ny) {
  const canvas = canvasRef.value
  let hit = false
  const next = strokes.value.map((s) => {
    if (s.deleted) return s
    if (strokeHit(s, nx, ny, 14 * dpr, canvas.width, canvas.height)) {
      hit = true
      return { ...s, deleted: true }
    }
    return s
  })
  if (hit) {
    strokes.value = next
    redraw()
  }
}

// 导出 PNG（供 OCR 用；父组件调）
function exportPng() {
  return inkToDataURL({ strokes: strokes.value }, 1024)
}
defineExpose({ exportPng })

onMounted(() => {
  nextTick(() => {
    fitCanvas()
    if (wrapRef.value && window.ResizeObserver) {
      ro = new ResizeObserver(() => fitCanvas())
      ro.observe(wrapRef.value)
    }
  })
})
onBeforeUnmount(() => {
  if (ro) ro.disconnect()
})
</script>

<template>
  <div class="ink-page">
    <div v-if="!readonly" class="ink-toolbar">
      <span class="ink-tool-group">
        <button class="ink-tool" :class="{ on: tool === 'pen' }" @click="tool = 'pen'"><AppIcon name="pen" /> 笔</button>
        <button class="ink-tool" :class="{ on: tool === 'eraser' }" @click="tool = 'eraser'"><AppIcon name="eraser" /> 橡皮</button>
      </span>
      <span class="ink-tool-group ink-colors">
        <button
          v-for="c in INK_COLORS"
          :key="c.value"
          class="ink-color"
          :class="{ on: color === c.value && tool === 'pen' }"
          :style="{ '--ink-c': c.value }"
          :title="c.name"
          @click="color = c.value; tool = 'pen'"
        ><i></i>{{ c.name }}</button>
      </span>
      <span class="ink-tool-group ink-widths">
        <button
          v-for="w in INK_WIDTHS"
          :key="w.value"
          class="ink-width"
          :class="{ on: width === w.value }"
          @click="width = w.value"
        ><i :style="{ height: w.value + 'px' }"></i>{{ w.name }}</button>
      </span>
      <span class="ink-tool-group ink-undo">
        <button class="ink-tool" :disabled="!canUndo" @click="undo">撤销</button>
        <button class="ink-tool" :disabled="!canRedo" @click="redo">重做</button>
      </span>
    </div>
    <div ref="wrapRef" class="ink-canvas-wrap">
      <canvas
        ref="canvasRef"
        class="ink-canvas"
        :class="{ readonly }"
        @pointerdown="onDown"
        @pointermove="onMove"
        @pointerup="onUp"
        @pointercancel="onUp"
        @pointerleave="onUp"
      />
    </div>
  </div>
</template>

<style scoped>
.ink-page { width: 100%; max-width: 794px; margin: 0 auto; }
.ink-toolbar {
  display: flex; flex-wrap: wrap; align-items: center; gap: var(--sp-2);
  padding: var(--sp-2) 10px; margin-bottom: 10px;
  background: var(--btn-bg, #fff); border: 1px solid var(--border, #e5ddd0);
  border-radius: var(--r-md);
}
.ink-tool-group { display: inline-flex; align-items: center; gap: var(--sp-1); }
.ink-tool {
  display: inline-flex; align-items: center; gap: var(--sp-1);
  padding: 6px var(--sp-3); min-height: 36px; border-radius: 999px;
  border: 1px solid var(--border, #e5ddd0); background: transparent;
  color: var(--text2, #6b6257); font-size: var(--fs-md); cursor: pointer;
}
.ink-tool.on {
  background: color-mix(in srgb, var(--brand-1, #9a6a35) 12%, transparent);
  border-color: color-mix(in srgb, var(--brand-1, #9a6a35) 45%, transparent);
  color: var(--brand-1, #9a6a35);
}
.ink-tool:disabled { opacity: 0.4; cursor: default; }
.ink-color {
  display: inline-flex; align-items: center; gap: 5px;
  padding: 5px 10px; min-height: 36px; border-radius: 999px;
  border: 1px solid var(--border, #e5ddd0); background: transparent;
  color: var(--text2, #6b6257); font-size: 12.5px; cursor: pointer;
}
.ink-color i {
  width: 12px; height: 12px; border-radius: 50%;
  background: var(--ink-c); display: inline-block; flex-shrink: 0;
}
.ink-color.on {
  border-color: var(--ink-c);
  color: var(--text1, #2b2620);
  box-shadow: 0 0 0 1px var(--ink-c) inset;
}
.ink-width {
  display: inline-flex; align-items: center; gap: 6px;
  padding: 5px 10px; min-height: 36px; border-radius: 999px;
  border: 1px solid var(--border, #e5ddd0); background: transparent;
  color: var(--text2, #6b6257); font-size: 12.5px; cursor: pointer;
}
.ink-width i { width: 18px; background: var(--text1, #2b2620); border-radius: 2px; display: inline-block; }
.ink-width.on {
  border-color: color-mix(in srgb, var(--brand-1, #9a6a35) 45%, transparent);
  color: var(--brand-1, #9a6a35);
}
.ink-canvas-wrap {
  width: 100%;
  border: 1px solid #e0d6c2; border-radius: 6px;
  overflow: hidden; background: #f5efe2;
  overscroll-behavior: none;
}
.ink-canvas {
  display: block; width: 100%;
  touch-action: none; cursor: crosshair;
  -webkit-user-select: none; user-select: none;
  -webkit-touch-callout: none;
}
.ink-canvas.readonly { cursor: default; }
</style>
