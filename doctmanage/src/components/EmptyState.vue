<!-- 统一空状态（P1-2，参考 Linear：线条插画 + 一句话 + 一个按钮）。
     用法：<EmptyState icon="star" title="还没有收藏" text="在笔记页点「收藏」，这里就会出现" cta-text="去广场看看" @cta="..." />
     secondary-cta-text / @cta-secondary 可选，用于需要两个按钮的场景（如复习完成态）。
     没有 CTA 时只显示插画 + 文案，不硬造按钮。 -->
<template>
  <div class="empty-state" role="status">
    <div class="es-ico"><AppIcon :name="icon" /></div>
    <h3 class="es-title">{{ title }}</h3>
    <p v-if="text" class="es-text">{{ text }}</p>
    <p v-if="hint" class="es-hint">{{ hint }}</p>
    <div v-if="ctaText || secondaryCtaText" class="es-acts">
      <button v-if="ctaText" class="es-cta" type="button" @click="$emit('cta')">{{ ctaText }}</button>
      <button v-if="secondaryCtaText" class="es-cta ghost" type="button" @click="$emit('cta-secondary')">{{ secondaryCtaText }}</button>
    </div>
  </div>
</template>

<script setup>
import AppIcon from '@/design/AppIcon.vue'

defineProps({
  icon: { type: String, default: 'doc' },
  title: { type: String, required: true },
  text: { type: String, default: '' },
  hint: { type: String, default: '' },
  ctaText: { type: String, default: '' },
  secondaryCtaText: { type: String, default: '' },
})
defineEmits(['cta', 'cta-secondary'])
</script>

<style scoped>
.empty-state { text-align: center; padding: 28px var(--sp-4); }
.es-ico {
  display: inline-flex;
  width: 56px;
  height: 56px;
  border-radius: 50%;
  align-items: center;
  justify-content: center;
  margin-bottom: 14px;
  background: color-mix(in srgb, var(--brand-1) 10%, transparent);
  color: var(--brand-1);
}
.es-ico .app-ic { width: 30px; height: 30px; }
.es-title { margin: 0 0 6px; font-family: var(--font-display); font-size: 17px; font-weight: var(--fw-bold); color: var(--text1); }
.es-text { margin: 0; font-size: var(--fs-md); color: var(--text2); line-height: 1.7; }
.es-hint { margin: 6px 0 0; font-size: var(--fs-sm); color: var(--text2); opacity: .8; line-height: 1.7; }
.es-acts { display: flex; gap: 10px; justify-content: center; margin-top: 14px; flex-wrap: wrap; }
.es-cta {
  border: none;
  border-radius: 999px;
  padding: 10px 22px;
  min-height: 44px;
  background: var(--brand-1);
  color: #fff;
  font-size: 13.5px;
  font-weight: var(--fw-bold);
  cursor: pointer;
}
.es-cta:active { transform: scale(.97); }
.es-cta.ghost { background: transparent; color: var(--text1); border: 1px solid var(--border); }
</style>
