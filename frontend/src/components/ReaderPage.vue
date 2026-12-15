<script setup lang="ts">
import { ref, watch } from 'vue'
import { AnnotationMode, TextLayer } from 'pdfjs-dist/legacy/build/pdf.mjs'
import type { PDFDocumentProxy, RenderTask } from 'pdfjs-dist/legacy/build/pdf.mjs'
import type { PageRect } from '../readerMarks'

const props = defineProps<{
  pdf: PDFDocumentProxy
  number: number
  scale: number
  current: boolean
  highlights: PageRect[]
  citation: PageRect[]
}>()
const emit = defineEmits<{ measure: [number: number, width: number, height: number] }>()
const pixels = ref<HTMLDivElement>()
const text = ref<HTMLDivElement>()
const paper = ref<HTMLDivElement>()
const busy = ref(true)
const error = ref(false)

function position(rect: PageRect) {
  return { left: rect.x * 100 + '%', top: rect.y * 100 + '%',
    width: rect.width * 100 + '%', height: rect.height * 100 + '%' }
}

watch([() => props.scale, pixels, text, paper], async ([scale, surface, layer, sheet], _, cleanup) => {
  if (!surface || !layer || !sheet) return
  let cancelled = false
  let render: RenderTask | undefined
  let textLayer: TextLayer | undefined
  let pendingFrame: HTMLCanvasElement | undefined
  cleanup(() => {
    cancelled = true
    render?.cancel()
    textLayer?.cancel()
    if (pendingFrame) pendingFrame.width = 0
  })
  busy.value = true
  error.value = false
  try {
    const pdfPage = await props.pdf.getPage(props.number)
    if (cancelled) return
    const natural = pdfPage.getViewport({ scale: 1 })
    emit('measure', props.number, natural.width, natural.height)
    if (props.scale !== scale) return
    const viewport = pdfPage.getViewport({ scale })
    const ratio = Math.min(window.devicePixelRatio || 1, 2, 4096 / viewport.width, 4096 / viewport.height)
    const frame = document.createElement('canvas')
    pendingFrame = frame
    frame.setAttribute('aria-label', `PDF 第 ${props.number} 页`)
    frame.width = Math.max(1, Math.floor(viewport.width * ratio))
    frame.height = Math.max(1, Math.floor(viewport.height * ratio))
    render = pdfPage.render({ canvas: frame, viewport, transform: [ratio, 0, 0, ratio, 0, 0],
      annotationMode: AnnotationMode.DISABLE })
    await render.promise
    if (cancelled) return
    const previous = surface.querySelector('canvas')
    surface.replaceChildren(frame)
    pendingFrame = undefined
    if (previous) previous.width = 0
    sheet.style.setProperty('--total-scale-factor', String(scale * pdfPage.userUnit))
    sheet.style.setProperty('--scale-round-x', '1px')
    sheet.style.setProperty('--scale-round-y', '1px')
    layer.replaceChildren()
    textLayer = new TextLayer({ textContentSource: pdfPage.streamTextContent(), container: layer, viewport })
    try { await textLayer.render() }
    catch { if (!cancelled) layer.replaceChildren() }
  } catch {
    if (!cancelled) error.value = true
  } finally {
    if (!cancelled) busy.value = false
  }
}, { flush: 'post' })
</script>

<template>
  <div ref="paper" class="pdf-sheet" :class="{ 'pdf-rendering': busy }">
    <div ref="pixels" class="pdf-pixels"></div>
    <p v-if="error" class="error pdf-page-message" role="alert">第 {{ number }} 页无法渲染。</p>
    <p v-else-if="busy && current" class="pdf-page-message muted" role="status">正在渲染第 {{ number }} 页…</p>
    <div class="reader-highlights" aria-hidden="true">
      <span v-for="(rect, index) in highlights" :key="index" :style="position(rect)"></span>
      <span v-for="(rect, index) in citation" :key="'citation-' + index" class="note-source-highlight" :style="position(rect)"></span>
    </div>
    <div ref="text" class="textLayer"></div>
  </div>
</template>
