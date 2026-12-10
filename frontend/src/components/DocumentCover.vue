<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue'
import { FileText } from 'lucide-vue-next'

const props = defineProps<{ id: string }>()
const target = ref<HTMLElement>()
const image = ref('')
const unavailable = ref(false)
const controller = new AbortController()
let observer: IntersectionObserver | undefined

async function render() {
  try {
    const { loadCover } = await import('../pdf')
    image.value = await loadCover(props.id, controller.signal)
  } catch {
    if (!controller.signal.aborted) unavailable.value = true
  }
}

onMounted(() => {
  observer = new IntersectionObserver(([entry]) => {
    if (entry.isIntersecting) {
      observer?.disconnect()
      void render()
    }
  }, { rootMargin: '100px' })
  if (target.value) observer.observe(target.value)
})
onUnmounted(() => { observer?.disconnect(); controller.abort() })
</script>

<template>
  <span ref="target" class="document-cover" :class="{ 'cover-unavailable': unavailable }" aria-hidden="true">
    <img v-if="image" :src="image" alt="" decoding="async" />
    <FileText v-else :size="21" />
  </span>
</template>
