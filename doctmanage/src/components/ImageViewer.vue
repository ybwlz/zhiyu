<template>
  <Teleport to="body">
    <div
      v-if="visible" class="img-viewer" role="dialog" aria-modal="true" :aria-label="$t('大图预览')" v-trap="close" @click.self="close" @wheel.prevent="onWheel"
      @touchstart="onTouchStart" @touchmove.prevent="onTouchMove" @touchend="onTouchEnd"
      @pointerdown="onPointerDown" @pointermove="onPointerMove" @pointerup="onPointerUp" @pointercancel="onPointerUp"
    >
      <img
        v-if="!loadError"
        :src="url" :alt="$t('大图预览')" draggable="false"
        :style="{ transform: `translate(${tx}px, ${ty}px) scale(${scale})` }"
        @click.stop @dblclick.stop="toggleZoom" @error="loadError = true"
      />
      <p v-else class="iv-error" @click.stop>{{ $t('图片加载失败，可能是图片已被删除或网络不通') }}</p>
      <button class="iv-close" @click="close" :title="$t('关闭 (Esc)')" :aria-label="$t('关闭大图')">✕</button>
      <span class="iv-hint">{{ $t('双指缩放 · 拖动查看 · 双击放大/还原 · 点击空白处关闭') }}</span>
    </div>
  </Teleport>
</template>

<script>
export default {
  name: 'ImageViewer',
  props: {
    visible: { type: Boolean, default: false },
    url: { type: String, default: '' },
  },
  emits: ['close'],
  data() {
    return { scale: 1, tx: 0, ty: 0, loadError: false }
  },
  watch: {
    url() { this.reset() },
    visible(v) {
      if (v) {
        this.reset()
        this._onKey = (e) => { if (e.key === 'Escape') this.close() }
        window.addEventListener('keydown', this._onKey)
      } else if (this._onKey) {
        window.removeEventListener('keydown', this._onKey)
        this._onKey = null
      }
    },
  },
  beforeUnmount() {
    if (this._onKey) window.removeEventListener('keydown', this._onKey)
  },
  methods: {
    close() { this.$emit('close') },
    reset() { this.scale = 1; this.tx = 0; this.ty = 0; this.loadError = false },
    clampScale(s) { return Math.min(5, Math.max(1, s)) },
    toggleZoom() {
      if (this.scale > 1) this.reset()
      else this.scale = 2
    },
    onWheel(e) {
      const next = this.clampScale(this.scale * (e.deltaY < 0 ? 1.15 : 0.87))
      this.scale = next
      if (next === 1) { this.tx = 0; this.ty = 0 }
    },
    // ── 触摸：双指捏合缩放，单指（放大后）拖动，双击放大/还原 ──
    onTouchStart(e) {
      if (e.touches.length === 2) {
        this._pinch = { d: this._dist(e.touches), scale: this.scale }
        this._drag = null
      } else if (e.touches.length === 1) {
        const t = e.touches[0]
        const now = Date.now()
        if (this._lastTap && now - this._lastTap < 300) {
          this.toggleZoom()
          this._lastTap = 0
          this._drag = null
          return
        }
        this._lastTap = now
        this._drag = { x: t.clientX, y: t.clientY, tx: this.tx, ty: this.ty }
      }
    },
    onTouchMove(e) {
      if (e.touches.length === 2 && this._pinch) {
        this.scale = this.clampScale(this._pinch.scale * (this._dist(e.touches) / this._pinch.d))
        if (this.scale === 1) { this.tx = 0; this.ty = 0 }
      } else if (e.touches.length === 1 && this._drag && this.scale > 1) {
        const t = e.touches[0]
        this.tx = this._drag.tx + (t.clientX - this._drag.x)
        this.ty = this._drag.ty + (t.clientY - this._drag.y)
      }
    },
    onTouchEnd(e) {
      if (e.touches.length < 2) this._pinch = null
      if (e.touches.length === 0) this._drag = null
    },
    _dist(touches) {
      const dx = touches[0].clientX - touches[1].clientX
      const dy = touches[0].clientY - touches[1].clientY
      return Math.hypot(dx, dy) || 1
    },
    // ── 鼠标：放大后拖动 ──
    onPointerDown(e) {
      if (e.pointerType !== 'mouse' || this.scale <= 1) return
      this._mouseDrag = { x: e.clientX, y: e.clientY, tx: this.tx, ty: this.ty }
    },
    onPointerMove(e) {
      if (!this._mouseDrag) return
      this.tx = this._mouseDrag.tx + (e.clientX - this._mouseDrag.x)
      this.ty = this._mouseDrag.ty + (e.clientY - this._mouseDrag.y)
    },
    onPointerUp() { this._mouseDrag = null },
  },
}
</script>

<style scoped>
.img-viewer {
  position: fixed; inset: 0; z-index: 2000; /* 盖过阅读器上下栏/宠物/AI球，提示不与底栏叠字 */
  background: rgba(0, 0, 0, .8);
  display: flex; align-items: center; justify-content: center;
  cursor: zoom-out;
  touch-action: none;
  overflow: hidden;
}
.img-viewer img {
  max-width: 92vw; max-height: 86vh;
  border-radius: 10px;
  box-shadow: 0 12px 60px rgba(0, 0, 0, .65);
  cursor: grab;
  user-select: none;
  -webkit-user-select: none;
  will-change: transform;
}
.iv-close {
  position: fixed; top: 18px; right: 22px;
  width: 40px; height: 40px; border-radius: 50%; border: none;
  background: rgba(255, 255, 255, .14); color: #fff; font-size: var(--fs-lg);
  cursor: pointer; transition: background .15s;
  z-index: 1;
}
.iv-close:hover { background: rgba(255, 255, 255, .3); }
.iv-error { color: rgba(255,255,255,.9); font-size: 14px; background: rgba(255,255,255,.1); padding: 16px 22px; border-radius: 12px; margin: 0 20px; text-align: center; }
.iv-hint { position: fixed; bottom: calc(22px + var(--sab, 0px)); left: 50%; transform: translateX(-50%); font-size: var(--fs-sm); color: rgba(255,255,255,.85); white-space: nowrap; background: rgba(0,0,0,.55); padding: 6px 14px; border-radius: 999px; max-width: calc(100vw - 24px); overflow: hidden; text-overflow: ellipsis; }
</style>
