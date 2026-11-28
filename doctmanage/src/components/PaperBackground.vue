<!-- 暖纸背景：应用层（paper 主题）的固定底色。
     只有极淡的暖光晕，没有太阳云朵——应用里不要装饰性风景。 -->
<template>
  <div class="paper-bg" aria-hidden="true" />
</template>

<style scoped>
.paper-bg {
  position: fixed;
  inset: 0;
  z-index: 0;
  background-color: #f5efe2;
  background-image:
    radial-gradient(900px 520px at 85% -10%, rgba(255, 243, 210, .85), transparent 62%),
    radial-gradient(760px 520px at -12% 112%, rgba(232, 218, 192, .65), transparent 62%);
}
</style>
