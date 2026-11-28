/* 官网子页面滚动渐现（与 Home.vue 同款 IntersectionObserver 实现） */
import { onMounted, onUnmounted } from 'vue'

export function useSiteReveal() {
  let io = null
  onMounted(() => {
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
