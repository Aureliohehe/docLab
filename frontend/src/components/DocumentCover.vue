<script setup lang="ts">
import { onMounted, onUnmounted, ref, watch } from 'vue'
import { FileText } from 'lucide-vue-next'

const props = withDefaults(defineProps<{ id: string; page?: number; artifact?: boolean }>(), { page: 1 })
const target = ref<HTMLElement>()
const visible = ref(false)
const image = ref('')
const unavailable = ref(false)
let observer: IntersectionObserver | undefined

watch([visible, () => props.id, () => props.page, () => props.artifact], async ([onscreen, id, page, artifact], _, onCleanup) => {
  if (!onscreen) return
  image.value = ''
  unavailable.value = false
  const controller = new AbortController()
  onCleanup(() => controller.abort())
  try {
    const { loadCover } = await import('../pdf')
    const preview = await loadCover(id, controller.signal, page, artifact)
    if (!controller.signal.aborted) image.value = preview
  } catch {
    if (!controller.signal.aborted) unavailable.value = true
  }
})

onMounted(() => {
  observer = new IntersectionObserver(([entry]) => {
    if (entry.isIntersecting) {
      visible.value = true
      observer?.disconnect()
    }
  }, { rootMargin: '100px' })
  if (target.value) observer.observe(target.value)
})
onUnmounted(() => observer?.disconnect())
</script>

<template>
  <span ref="target" class="document-cover" :class="{ 'cover-unavailable': unavailable }" aria-hidden="true">
    <img v-if="image" :src="image" alt="" decoding="async" @error="image = ''; unavailable = true" />
    <FileText v-else-if="unavailable" :size="21" />
    <span v-else class="cover-placeholder"></span>
  </span>
</template>
