<script setup lang="ts"></script>

<template>
  <div class="page">
    <div class="section-card not-found">
      <div class="code">404</div>
      <h1>页面不存在</h1>
      <p class="muted">请检查地址，或返回商机列表重新选择案例。</p>
      <RouterLink to="/opportunities">
        <el-button type="primary">返回我的商机</el-button>
      </RouterLink>
    </div>
  </div>
</template>

<style scoped>
.not-found {
  padding: 60px 28px;
  text-align: center;
}

.code {
  color: var(--brand);
  font-family: var(--font-num);
  font-size: 56px;
  font-weight: 800;
  line-height: 1;
}

h1 {
  margin: 10px 0 4px;
  font-size: 22px;
}

p {
  margin: 0 0 20px;
}
</style>
