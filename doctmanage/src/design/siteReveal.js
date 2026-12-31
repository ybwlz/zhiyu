/* 官网子页面滚动渐现（与 Home.vue 同款 IntersectionObserver 实现） */
import { onMounted, onUnmounted } from 'vue'

export function useSiteReveal() {
  let io = null
  onMounted(() => {
    // 无 IO（老浏览器/异常环境）时直接全显：.reveal 默认 opacity:0，
    // 没兜底整段官网内容会永远看不见，渐现不值得拿内容可见性换。
    if (typeof IntersectionObserver === 'undefined') {
      document.querySelectorAll('.kb-site .reveal').forEach((el) => el.classList.add('in'))
      return
    }
    io = new IntersectionObserver((entries) => {
      entries.forEach((e) => {
        if (e.isIntersecting) {
          e.target.classList.add('in')
          io.unobserve(e.target)
        }
      })
    }, { threshold: 0.08 })
    document.querySelectorAll('.kb-site .reveal').forEach((el) => io.observe(el))
  })
  onUnmounted(() => {
    if (io) io.disconnect()
  })
}
