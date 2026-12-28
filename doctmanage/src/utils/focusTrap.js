// 弹窗/菜单键盘基线（2026-12-27 网页键盘深走）：
// 此前自绘浮层（采集面板、裁剪、书签、主题下拉、商城确认框…）全靠鼠标：
// Esc 关不掉、Tab 会跑到背景页面、关掉后焦点丢回 body 从头 Tab。
// v-trap="closeFn" 挂在浮层根元素上统一补齐（菜单用 v-trap.menu：Tab 关菜单不圈焦点）：
//   - 打开：记住触发元素，焦点进浮层第一个可聚焦元素（或浮层本身）
//   - Tab / Shift+Tab：在浮层内循环，不跑到背景
//   - Esc：调用 closeFn 关闭（closeFn 可选；不传则只做陷阱不关）
//   - ↑/↓：在浮层内可聚焦元素间移动（菜单方向键；输入框/文本域里不抢）
//   - 关闭（卸载）：焦点回触发元素
// Element Plus 的 el-dialog/el-dropdown 自带这些，不用挂。
const FOCUSABLE =
  'a[href], button:not([disabled]), input:not([disabled]):not([type="hidden"]), ' +
  'select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'

// 浮层栈：只让最上面一层处理键盘。监听挂 document 而不是浮层本身——
// 购买这类按钮 busy 时被 disabled，焦点会掉回 body，挂在浮层上的监听
// 就再也收不到 Esc/Tab（2026-12-29 弱网复走实测：断线后 Esc 关不掉确认框）。
const trapStack = []

function focusables(el) {
  return [...el.querySelectorAll(FOCUSABLE)].filter(
    (n) => n.offsetParent !== null || n === document.activeElement,
  )
}

export const focusTrap = {
  mounted(el, binding) {
    const previouslyFocused = document.activeElement
    el._trapPrev = previouslyFocused && previouslyFocused !== document.body ? previouslyFocused : null
    el._trapClose = typeof binding.value === 'function' ? binding.value : null
    el._trapMenu = !!binding.modifiers.menu
    if (!el.hasAttribute('tabindex')) el.setAttribute('tabindex', '-1')
    el._trapKey = (e) => {
      if (trapStack[trapStack.length - 1] !== el) return
      const inside = el.contains(document.activeElement)
      if (e.key === 'Escape') {
        if (el._trapClose) { e.stopPropagation(); el._trapRestore = true; el._trapClose() }
        return
      }
      const items = focusables(el)
      if (!items.length) return
      const idx = items.indexOf(document.activeElement)
      if (e.key === 'Tab' && el._trapMenu) {
        if (!inside) return
        // 菜单不是弹窗：Tab 就关菜单并让焦点自然往下走，不圈住
        if (el._trapClose) el._trapClose()
        return
      }
      if (e.key === 'Tab') {
        if (e.shiftKey && (idx <= 0)) { e.preventDefault(); items[items.length - 1].focus() }
        else if (!e.shiftKey && (idx === items.length - 1 || idx === -1)) { e.preventDefault(); items[0].focus() }
      } else if ((e.key === 'ArrowDown' || e.key === 'ArrowUp') && inside) {
        const tag = document.activeElement?.tagName
        if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return
        e.preventDefault()
        const next = e.key === 'ArrowDown'
          ? items[(idx + 1) % items.length]
          : items[(idx - 1 + items.length) % items.length]
        next.focus()
      }
    }
    trapStack.push(el)
    document.addEventListener('keydown', el._trapKey)
    // 等浮层动画/定位落定再移焦点，避免抢走正在输入的焦点：
    // 若焦点已在浮层内（组件自己 autofocus 了输入框）就不动。
    requestAnimationFrame(() => {
      if (!el.isConnected || el.contains(document.activeElement)) return
      const items = focusables(el)
      ;(items[0] || el).focus({ preventScroll: true })
    })
  },
  updated(el, binding) {
    el._trapClose = typeof binding.value === 'function' ? binding.value : null
  },
  unmounted(el) {
    document.removeEventListener('keydown', el._trapKey)
    const si = trapStack.indexOf(el)
    if (si >= 0) trapStack.splice(si, 1)
    const prev = el._trapPrev
    // 弹窗关闭一律回触发元素；菜单只有 Esc 关闭才回（点选/Tab 关闭不抢焦点）
    if (el._trapMenu && !el._trapRestore) return
    if (prev && prev.isConnected && typeof prev.focus === 'function') {
      prev.focus({ preventScroll: true })
    }
  },
}

export default focusTrap
