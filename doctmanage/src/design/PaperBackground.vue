<!-- 暖纸背景：应用层（paper 主题）的固定底色。
     只有极淡的暖光晕 + 一层纸纹颗粒，没有太阳云朵——应用里不要装饰性风景。 -->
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
/* 细纸纹：SVG 噪点，极淡，只给纸面一点颗粒感 */
.paper-bg::after {
  content: '';
  position: absolute;
  inset: 0;
  opacity: .05;
  background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='160' height='160'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='0.9' numOctaves='2'/%3E%3C/filter%3E%3Crect width='160' height='160' filter='url(%23n)' opacity='0.6'/%3E%3C/svg%3E");
}
</style>
