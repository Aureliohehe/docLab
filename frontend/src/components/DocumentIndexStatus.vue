<script setup lang="ts">
import { computed } from 'vue'
import type { IndexStatus } from '../api'

const props = defineProps<{ index?: Pick<IndexStatus, 'status' | 'method' | 'chunk_count'> | null }>()
const status = computed(() => {
  const index = props.index
  if (index === undefined) return undefined
  if (index?.status === 'queued' || index?.status === 'running') return { tone: 'pending', label: '索引处理中' }
  if (index?.status === 'failed') return { tone: 'danger', label: '索引失败' }
  if (index?.chunk_count) return { tone: 'success', label: index.method === 'ocr' ? 'OCR 已索引' : '已建立索引' }
  if (index?.status === 'succeeded') return { tone: 'neutral', label: '无可检索文本' }
  return { tone: 'neutral', label: '未建立索引' }
})
</script>

<template>
  <span v-if="status" class="index-status" :data-tone="status.tone">{{ status.label }}</span>
</template>
