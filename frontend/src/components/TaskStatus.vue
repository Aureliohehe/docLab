<script setup lang="ts">
import type { ProcessingTask } from '../api'
defineProps<{ status: ProcessingTask['status'] }>()
const labels = { queued: '排队中', running: '处理中', succeeded: '已完成', failed: '失败' }
</script>
<template><span :class="['status', status]"><i></i>{{ labels[status] }}</span></template>
