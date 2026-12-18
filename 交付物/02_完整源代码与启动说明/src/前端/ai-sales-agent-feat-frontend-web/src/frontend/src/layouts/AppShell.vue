<script setup lang="ts">
import { onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { User, Setting } from '@element-plus/icons-vue'
import { useCaseStore } from '@/stores/case'
import CompanionPet from '@/components/CompanionPet.vue'

const caseStore = useCaseStore()
const route = useRoute()
const router = useRouter()

onMounted(async () => {
  await caseStore.loadCases()
  // 本地持久化的 caseId 可能指向已删除的商机，回落到第一个商机或清空。
  if (!caseStore.cases.some((item) => item.caseId === caseStore.caseId)) {
    caseStore.caseId = caseStore.cases[0]?.caseId ?? ''
  }
})

function isActive(prefix: string): boolean {
  return route.path === prefix || route.path.startsWith(`${prefix}/`)
}

function onCaseChange(caseId: string): void {
  if (!caseId) return
  // 只负责导航，案例数据由详情页根据路由参数加载，避免与 at 查询参数的更新竞争。
  router.push(`/opportunities/${caseId}/risks`)
}
</script>

<template>
  <div class="shell">
    <header class="topbar">
      <div class="topbar-inner">
        <RouterLink class="brand" to="/chat">
          <span class="brand-mark" aria-hidden="true">
            <span></span><span></span><span></span>
          </span>
          <span class="brand-name">商机顾问</span>
          <span class="brand-divider"></span>
          <span class="brand-sub">研发数据平台 · 模拟案例</span>
        </RouterLink>

        <nav class="nav" aria-label="主导航">
          <RouterLink class="nav-item" :class="{ active: isActive('/chat') }" to="/chat">
            对话
          </RouterLink>
          <RouterLink
            class="nav-item"
            :class="{ active: isActive('/opportunities') }"
            to="/opportunities"
          >
            我的商机
          </RouterLink>
          <RouterLink class="nav-item" :class="{ active: isActive('/visits') }" to="/visits">
            拜访计划
          </RouterLink>
        </nav>

        <div class="top-actions">
          <el-select
            :model-value="caseStore.caseId"
            class="case-select"
            size="small"
            filterable
            aria-label="切换案例"
            @change="onCaseChange"
          >
            <el-option
              v-for="item in caseStore.cases"
              :key="item.caseId"
              :label="item.displayName ?? item.caseId"
              :value="item.caseId"
            />
          </el-select>
          <RouterLink
            class="settings-link"
            :class="{ active: isActive('/settings/models') }"
            to="/settings/models"
          >
            <el-icon><Setting /></el-icon>
            模型设置
          </RouterLink>
          <span class="avatar" aria-label="当前用户">
            <el-icon><User /></el-icon>
          </span>
        </div>
      </div>
    </header>

    <main class="shell-main">
      <RouterView />
    </main>

    <CompanionPet />
  </div>
</template>

<style scoped>
.shell {
  min-height: 100vh;
}

.topbar {
  position: sticky;
  top: 0;
  z-index: 20;
  height: 64px;
  background: rgba(255, 255, 255, 0.92);
  border-bottom: 1px solid var(--border);
  backdrop-filter: blur(10px);
}

.topbar-inner {
  display: flex;
  align-items: center;
  gap: 28px;
  max-width: 1280px;
  height: 100%;
  margin: 0 auto;
  padding: 0 28px;
}

.brand {
  display: flex;
  align-items: center;
  gap: 9px;
  min-width: 0;
}

.brand-mark {
  display: flex;
  flex-direction: column;
  gap: 2px;
  transform: skewX(-18deg);
}

.brand-mark span {
  width: 16px;
  height: 3px;
  border-radius: 2px;
  background: var(--brand);
}

.brand-mark span:nth-child(2) {
  width: 11px;
  background: #9184f9;
}

.brand-mark span:nth-child(3) {
  width: 7px;
  background: #b0a7fb;
}

.brand-name {
  font-size: 18px;
  font-weight: 700;
  letter-spacing: 0.5px;
}

.brand-divider {
  width: 1px;
  height: 16px;
  margin: 0 4px;
  background: var(--border-strong);
}

.brand-sub {
  color: var(--text-secondary);
  font-size: 12px;
  white-space: nowrap;
}

.nav {
  display: flex;
  align-items: center;
  gap: 6px;
}

.nav-item {
  position: relative;
  padding: 8px 14px;
  border-radius: 8px;
  color: var(--text-secondary);
  font-size: 14px;
  transition:
    color 0.15s ease,
    background 0.15s ease;
}

.nav-item:hover {
  color: var(--brand-deep);
  background: #faf9ff;
}

.nav-item.active {
  color: var(--brand-deep);
  background: var(--brand-weak);
  font-weight: 600;
}

.top-actions {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-left: auto;
}

.case-select {
  width: 230px;
}

.avatar {
  display: grid;
  place-items: center;
  width: 32px;
  height: 32px;
  border-radius: 50%;
  color: var(--brand-deep);
  background: var(--brand-weak);
  border: 1px solid rgba(108, 91, 246, 0.2);
}

.settings-link {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 6px 10px;
  border-radius: 8px;
  color: var(--text-secondary);
  font-size: 13px;
  white-space: nowrap;
}

.settings-link:hover,
.settings-link.active {
  color: var(--brand-deep);
  background: var(--brand-weak);
}

.shell-main {
  min-height: calc(100vh - 64px);
}

@media (max-width: 1100px) {
  .brand-sub,
  .brand-divider {
    display: none;
  }

  .nav-item {
    padding: 8px 9px;
    font-size: 13px;
  }

  .case-select {
    width: 145px;
  }
}

@media (max-width: 820px) {
  .topbar {
    height: auto;
  }

  .topbar-inner {
    flex-wrap: wrap;
    gap: 10px;
    padding: 12px 16px;
  }

  .nav {
    order: 3;
    width: 100%;
    overflow-x: auto;
  }

  .top-actions {
    margin-left: auto;
  }
}
</style>
