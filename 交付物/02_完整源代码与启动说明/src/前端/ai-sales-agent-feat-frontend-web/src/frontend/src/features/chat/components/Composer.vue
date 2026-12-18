<script setup lang="ts">
import { ref } from 'vue'
import { ElMessage } from 'element-plus'
import { Paperclip, Promotion } from '@element-plus/icons-vue'
import { chatBackend } from '@/api/chatBackend'

const props = defineProps<{
  sending?: boolean
  disabled?: boolean
  stoppable?: boolean
}>()

const emit = defineEmits<{
  send: [text: string]
  upload: [file: File]
  stop: []
}>()

const text = ref('')
const textareaRef = ref<HTMLTextAreaElement>()
const fileInputRef = ref<HTMLInputElement>()
const ACCEPT = '.pdf,.docx,.doc,.json,.txt,.md'
const MAX_BYTES = 10 * 1024 * 1024

function openFilePicker(): void {
  if (props.sending || props.disabled) return
  fileInputRef.value?.click()
}

function onFileChange(event: Event): void {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file) return
  if (file.size > MAX_BYTES) {
    ElMessage.warning('文件不能超过 10MB')
    return
  }
  emit('upload', file)
}

function submit(): void {
  const value = text.value.trim()
  if (!value || props.sending || props.disabled) return
  emit('send', value)
  text.value = ''
}

function onKeydown(event: KeyboardEvent): void {
  if (event.key === 'Enter' && !event.shiftKey) {
    event.preventDefault()
    submit()
  }
}

function focus(): void {
  textareaRef.value?.focus()
}

function setText(value: string): void {
  text.value = value
  focus()
}

defineExpose({ focus, setText })
</script>

<template>
  <div class="composer">
    <textarea
      ref="textareaRef"
      v-model="text"
      class="composer-input"
      rows="2"
      placeholder="用一句话记录商机或拜访，例如：新建商机，某精密制造，今天第一次拜访，客户说预算要推迟到下一季度"
      data-testid="chat-composer"
      @keydown="onKeydown"
    ></textarea>
    <div class="composer-foot">
      <span class="muted small">
        Enter 发送 · Shift+Enter 换行 · {{ chatBackend.enabled ? '后端编排' : '本地 Mock 流程' }}
      </span>
      <div class="composer-actions">
        <input
          ref="fileInputRef"
          type="file"
          :accept="ACCEPT"
          hidden
          data-testid="chat-upload-input"
          @change="onFileChange"
        />
        <el-button
          size="small"
          :icon="Paperclip"
          :disabled="sending || disabled"
          title="上传 PDF / Word / JSON 文件"
          data-testid="chat-upload"
          @click="openFilePicker"
        >
          上传文件
        </el-button>
        <el-button v-if="sending && stoppable !== false" size="small" @click="emit('stop')">
          停止
        </el-button>
        <el-button
          type="primary"
          size="small"
          :icon="Promotion"
          :disabled="!text.trim() || sending || disabled"
          data-testid="chat-send"
          @click="submit"
        >
          发送
        </el-button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.composer {
  padding: 14px 18px 16px;
  border-top: 1px solid var(--border);
  background: #fff;
}

.composer-input {
  width: 100%;
  min-height: 54px;
  max-height: 160px;
  padding: 12px 14px;
  border: 1px solid var(--border-strong);
  border-radius: 12px;
  outline: none;
  resize: none;
  background: #fbfcff;
  color: var(--text-primary);
  font-family: inherit;
  font-size: 14px;
  line-height: 1.6;
  transition:
    border-color 0.15s ease,
    box-shadow 0.15s ease;
}

.composer-input:focus {
  border-color: rgba(108, 91, 246, 0.55);
  box-shadow: 0 0 0 3px rgba(108, 91, 246, 0.1);
  background: #fff;
}

.composer-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-top: 8px;
}

.composer-actions {
  display: flex;
  gap: 8px;
}

@media (max-width: 640px) {
  .composer-foot {
    flex-direction: column;
    align-items: flex-start;
  }
}
</style>
