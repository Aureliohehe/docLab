<script setup lang="ts">
import { Check, Circle, Clock3, LoaderCircle, X } from 'lucide-vue-next'
import type { TaskStatus } from '../api'
defineProps<{ status: TaskStatus }>()
const states = {
  queued: { label: '排队中', icon: Clock3 },
  running: { label: '处理中', icon: LoaderCircle },
  succeeded: { label: '已完成', icon: Check },
  failed: { label: '失败', icon: X },
  cancelled: { label: '已取消', icon: Circle },
}
</script>
<template><span :class="['status', 'task-status', status]"><component :is="states[status].icon" :size="12" aria-hidden="true" />{{ states[status].label }}</span></template>
