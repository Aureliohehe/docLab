<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue'
import { AnnotationMode } from 'pdfjs-dist/legacy/build/pdf.mjs'
import type { PDFDocumentProxy, RenderTask } from 'pdfjs-dist/legacy/build/pdf.mjs'

const props = defineProps<{ pdf: PDFDocumentProxy; page: number }>()
const canvas = ref<HTMLCanvasElement>()
const ready = ref(false)
let observer: IntersectionObserver | undefined
let render: RenderTask | undefined
let closed = false

async function draw() {
  if (closed || !canvas.value) return
  try {
    const page = await props.pdf.getPage(props.page)
    if (closed || !canvas.value) return
    const natural = page.getViewport({ scale: 1 })
    const viewport = page.getViewport({ scale: Math.min(148 / natural.width, 188 / natural.height) })
    const element = canvas.value
    element.width = Math.ceil(viewport.width)
    element.height = Math.ceil(viewport.height)
    render = page.render({ canvas: element, viewport, annotationMode: AnnotationMode.DISABLE })
    const timer = setTimeout(() => render?.cancel(), 8000)
    try {
      await render.promise
      ready.value = true
    } finally {
      clearTimeout(timer)
    }
  } catch { /* The page number stays available when its preview cannot render. */ }
}

onMounted(() => {
  observer = new IntersectionObserver(([entry]) => {
    if (!entry.isIntersecting) return
    observer?.disconnect()
    thumbnailQueue = thumbnailQueue.then(draw)
  })
  if (canvas.value) observer.observe(canvas.value)
})

onUnmounted(() => {
  closed = true
  observer?.disconnect()
  render?.cancel()
})
</script>

<script lang="ts">
let thumbnailQueue = Promise.resolve()
</script>

<template>
  <span class="page-thumbnail" aria-hidden="true"><canvas ref="canvas" :class="{ 'thumbnail-ready': ready }"></canvas></span>
</template>
