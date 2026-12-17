<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { storeToRefs } from 'pinia'
import { Connection, Key, Link, Lock } from '@element-plus/icons-vue'
import { useModelStore } from '@/stores/model'
import { USE_MOCK } from '@/api/client'
import AgentBHealthCard from '@/components/AgentBHealthCard.vue'
import type { ModelConfig, ModelProviderId } from '@/types/domain'

const modelStore = useModelStore()
const {
  providers,
  active,
  activeProvider,
  configured,
  maskedKey,
  testing,
  saving,
  testResult,
  error,
} = storeToRefs(modelStore)

const form = ref<ModelConfig>({ ...modelStore.active })
const apiKey = ref('')
const savedTip = ref('')

const provider = computed(() =>
  modelStore.providers.find((item) => item.id === form.value.provider),
)

const statusClass = computed(() => {
  if (!modelStore.configured) return 'empty'
  return 'ready'
})

onMounted(async () => {
  await modelStore.load()
  form.value = { ...modelStore.active }
})

function onProviderChange(id: ModelProviderId): void {
  modelStore.setProvider(id)
  form.value = { ...modelStore.active }
  apiKey.value = ''
  savedTip.value = ''
}

function applyKey(): void {
  if (!form.value.useServerKey && apiKey.value.trim()) {
    modelStore.setSessionKey(apiKey.value.trim())
  }
}

async function testConnection(): Promise<void> {
  savedTip.value = ''
  applyKey()
  await modelStore.test(form.value)
}

async function saveConfig(): Promise<void> {
  savedTip.value = ''
  applyKey()
  const ok = await modelStore.save(form.value)
  if (ok) savedTip.value = '已保存并启用当前模型配置'
}

function clearKey(): void {
  modelStore.clearKey()
  apiKey.value = ''
  savedTip.value = ''
}
</script>

<template>
  <div class="page">
    <div class="page-header">
      <div class="head-row">
        <div>
          <h1 class="page-title">模型设置</h1>
          <p class="page-subtitle">选择国内模型、测试连接并启用；Key 不写入前端构建产物</p>
        </div>
        <span class="status-pill" :class="statusClass">
          <el-icon><Connection /></el-icon>
          {{ configured ? `${activeProvider.name} · ${active.model}` : '未配置模型' }}
        </span>
      </div>
    </div>

    <el-alert
      v-if="USE_MOCK"
      class="mock-alert"
      type="warning"
      :closable="false"
      show-icon
      title="Mock 模式：连接测试为模拟结果，不会真实调用模型。"
      description="切换 VITE_USE_MOCK=false 并启动 Python 后端后，才会走真实 ModelGateway。"
    />

    <AgentBHealthCard />

    <div class="settings-layout">
      <div class="provider-card card">
        <h2 class="card-title">模型厂商</h2>
        <p class="muted small provider-tip">默认提供常用国内厂商，后续可在注册表中继续增加。</p>
        <button
          v-for="item in providers"
          :key="item.id"
          type="button"
          class="provider-item"
          :class="{ active: item.id === form.provider }"
          @click="onProviderChange(item.id)"
        >
          <span class="provider-name">{{ item.name }}</span>
          <span class="provider-desc">{{ item.description }}</span>
        </button>
      </div>

      <div class="form-card card">
        <h2 class="card-title">连接配置</h2>

        <div class="form-grid">
          <div class="field">
            <label class="field-label">厂商</label>
            <el-select
              :model-value="form.provider"
              filterable
              style="width: 100%"
              @update:model-value="onProviderChange"
            >
              <el-option
                v-for="item in providers"
                :key="item.id"
                :label="item.name"
                :value="item.id"
              />
            </el-select>
          </div>

          <div class="field">
            <label class="field-label">模型</label>
            <el-select
              v-model="form.model"
              filterable
              allow-create
              default-first-option
              placeholder="选择或手填模型名称"
              style="width: 100%"
            >
              <el-option
                v-for="item in provider?.models ?? []"
                :key="item"
                :label="item"
                :value="item"
              />
            </el-select>
            <div class="field-hint">模型 ID 以厂商控制台为准，可直接手填。</div>
          </div>

          <div class="field field-wide">
            <label class="field-label">Base URL</label>
            <el-input v-model="form.baseUrl" placeholder="https://api.example.com/v1" clearable />
            <div class="field-hint">自定义兼容接口必填；其他厂商默认已填好，通常无需修改。</div>
          </div>

          <div class="field">
            <label class="field-label">Temperature</label>
            <el-slider v-model="form.temperature" :min="0" :max="2" :step="0.1" show-input />
          </div>

          <div class="field">
            <label class="field-label">Max Tokens</label>
            <el-input-number
              v-model="form.maxTokens"
              :min="256"
              :max="32768"
              :step="256"
              controls-position="right"
              style="width: 100%"
            />
          </div>
        </div>

        <div class="key-section">
          <div class="key-head">
            <div>
              <div class="field-label">API Key</div>
              <div class="field-hint">
                测试时只保留在当前会话；保存后写入后端共享配置，供对话抽取和 Agent A/B 共用。
              </div>
            </div>
            <el-switch
              v-model="form.useServerKey"
              active-text="使用服务端 Key"
              @change="savedTip = ''"
            />
          </div>

          <div class="key-row">
            <el-input
              v-model="apiKey"
              type="password"
              show-password
              :disabled="form.useServerKey"
              :placeholder="
                form.useServerKey
                  ? `服务端已配置${active.keyMasked ? '：' + active.keyMasked : ''}`
                  : maskedKey || '粘贴 API Key'
              "
              clearable
            >
              <template #prefix
                ><el-icon><Key /></el-icon
              ></template>
            </el-input>
            <el-button :disabled="form.useServerKey || !apiKey" @click="clearKey"
              >清除 Key</el-button
            >
          </div>
          <div v-if="form.useServerKey" class="server-key-tip">
            <el-icon><Lock /></el-icon>
            服务端已配置：{{ active.keyMasked || '已配置' }}；关闭后可只测试当前输入框里的 Key。
          </div>
        </div>

        <div class="actions">
          <el-button type="primary" :icon="Connection" :loading="testing" @click="testConnection">
            测试连接
          </el-button>
          <el-button :loading="saving" @click="saveConfig">保存并启用</el-button>
          <el-button
            v-if="provider?.docsUrl"
            link
            :icon="Link"
            tag="a"
            :href="provider.docsUrl"
            target="_blank"
            rel="noreferrer"
          >
            厂商文档
          </el-button>
        </div>

        <div v-if="savedTip" class="saved-tip">{{ savedTip }}</div>
        <div v-if="error" class="error-tip">{{ error }}</div>

        <div
          v-if="testResult"
          class="test-result"
          :class="{ ok: testResult.ok, fail: !testResult.ok }"
        >
          <div class="test-title">
            {{ testResult.ok ? '连接成功' : '连接失败' }}
            <span v-if="testResult.code" class="chip">{{ testResult.code }}</span>
          </div>
          <div class="test-message">{{ testResult.message }}</div>
          <div class="test-meta">
            模型：{{ testResult.model || '—' }} · 延迟：{{ testResult.latencyMs }} ms
          </div>
        </div>

        <div class="security-note">
          <el-icon><Lock /></el-icon>
          <div>
            <b>安全边界</b>
            <p>
              Key 保存在后端 <code>runtime/model_config.json</code>（已
              gitignore），不进入构建产物； 前端只做配置与连接测试，不直连模型厂商。不要把 Key 写进
              <code>VITE_*</code>、源码、URL 或导出文件。
            </p>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.head-row {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
}

.status-pill {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  max-width: 320px;
  padding: 4px 12px;
  overflow: hidden;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.status-pill.ready {
  color: #1c7c55;
  background: #e9f8f1;
  border: 1px solid #bfe8d7;
}

.status-pill.empty {
  color: #a26100;
  background: #fff8ec;
  border: 1px solid #f0c27a;
}

.mock-alert {
  margin-bottom: 16px;
}

.settings-layout {
  display: grid;
  grid-template-columns: 280px minmax(0, 1fr);
  gap: 16px;
  align-items: start;
}

.provider-card {
  padding: 16px;
}

.provider-tip {
  margin: -6px 0 12px;
}

.provider-item {
  display: flex;
  flex-direction: column;
  gap: 3px;
  width: 100%;
  margin-bottom: 6px;
  padding: 10px 12px;
  border: 1px solid transparent;
  border-radius: 8px;
  background: #fafbff;
  text-align: left;
  cursor: pointer;
  transition:
    border-color 0.15s ease,
    background 0.15s ease;
}

.provider-item:hover {
  background: #f6f4ff;
}

.provider-item.active {
  border-color: rgba(108, 91, 246, 0.45);
  background: var(--brand-weak);
}

.provider-name {
  color: var(--text-primary);
  font-size: 13px;
  font-weight: 650;
}

.provider-desc {
  color: var(--text-secondary);
  font-size: 11px;
  line-height: 1.4;
}

.form-card {
  padding: 20px 22px;
}

.form-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px 16px;
}

.field {
  min-width: 0;
}

.field-wide {
  grid-column: 1 / -1;
}

.field-label {
  display: block;
  margin-bottom: 5px;
  color: var(--text-secondary);
  font-size: 12px;
  font-weight: 600;
}

.field-hint {
  margin-top: 4px;
  color: var(--text-muted);
  font-size: 11px;
  line-height: 1.5;
}

.key-section {
  margin-top: 18px;
  padding-top: 16px;
  border-top: 1px dashed var(--border);
}

.key-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 8px;
}

.key-row {
  display: flex;
  gap: 8px;
}

.key-row .el-input {
  flex: 1;
}

.server-key-tip {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-top: 8px;
  color: #626a7d;
  font-size: 11px;
}

.actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  margin-top: 18px;
}

.saved-tip {
  margin-top: 10px;
  padding: 8px 10px;
  border-radius: 6px;
  background: #eefaf4;
  color: #1c7c55;
  font-size: 12px;
}

.error-tip {
  margin-top: 10px;
  padding: 8px 10px;
  border-radius: 6px;
  background: #fdf2f3;
  color: #8f1d24;
  font-size: 12px;
}

.test-result {
  margin-top: 14px;
  padding: 12px 14px;
  border-radius: 8px;
  border: 1px solid var(--border);
}

.test-result.ok {
  border-color: #bfe8d7;
  background: #f2fbf7;
}

.test-result.fail {
  border-color: #f6c9cd;
  background: #fdf2f3;
}

.test-title {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 3px;
  font-size: 13px;
  font-weight: 650;
}

.test-result.ok .test-title {
  color: #1c7c55;
}

.test-result.fail .test-title {
  color: #8f1d24;
}

.test-message {
  color: var(--text-primary);
  font-size: 12px;
}

.test-meta {
  margin-top: 4px;
  color: var(--text-secondary);
  font-size: 11px;
}

.security-note {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  margin-top: 18px;
  padding: 12px 14px;
  border-radius: 8px;
  background: #f8f9fd;
  color: var(--text-secondary);
  font-size: 12px;
}

.security-note b {
  color: var(--text-primary);
}

.security-note p {
  margin: 2px 0 0;
  line-height: 1.6;
}

.security-note code {
  padding: 0 4px;
  border-radius: 4px;
  background: #eef0f6;
}

@media (max-width: 900px) {
  .settings-layout {
    grid-template-columns: minmax(0, 1fr);
  }

  .form-grid {
    grid-template-columns: minmax(0, 1fr);
  }

  .head-row {
    flex-direction: column;
  }
}
</style>
