<script setup lang="ts">
defineProps<{ title: string; description?: string }>()
</script>

<template>
  <div class="empty-box">
    <strong>{{ title }}</strong>
    <span v-if="description">{{ description }}</span>
    <div v-if="$slots.default" class="empty-actions">
      <slot />
    </div>
  </div>
</template>

<style scoped>
.empty-actions {
  margin-top: 12px;
}
</style>
