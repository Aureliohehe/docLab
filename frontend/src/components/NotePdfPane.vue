<script setup lang="ts">
import { nextTick, ref, shallowRef, watch } from 'vue'
import { ArrowUpRight, ChevronLeft, ChevronRight, X } from 'lucide-vue-next'
import { AnnotationMode } from 'pdfjs-dist/legacy/build/pdf.mjs'
import type { PDFDocumentProxy } from 'pdfjs-dist'
import { openPdf } from '../pdf'
import type { NoteSource } from '../api'

const props = defineProps<{ documentId: string, documentName: string, page: number, source?: NoteSource, noteId?: string }>()
const emit = defineEmits<{ close: [], page: [number] }>()
const pdf = shallowRef<PDFDocumentProxy>()
const canvas = ref<HTMLCanvasElement>()
const paper = ref<HTMLElement>()
const loading = ref(false)
const error = ref('')
const retry = ref(0)

watch(() => [props.documentId, retry.value] as const, async ([id], _, cleanup) => {
  pdf.value = undefined
  error.value = ''
  loading.value = true
  const task = openPdf(id, true)
  let active = true
  const timer = window.setTimeout(() => {
    if (active && !pdf.value) {
      error.value = 'PDF 加载超时。'
      loading.value = false
      void task.destroy().catch(() => {})
    }
  }, 15_000)
  cleanup(() => {
    active = false
    window.clearTimeout(timer)
    void task.destroy().catch(() => {})
  })
  try {
    const result = await task.promise
    if (active) pdf.value = result
  } catch {
    if (active && !error.value) error.value = '无法加载原始 PDF。'
  } finally {
    window.clearTimeout(timer)
    if (active) loading.value = false
  }
}, { immediate: true })

watch([pdf, () => props.page], async ([document, number], _, cleanup) => {
  if (!document) return
  let active = true
  let task: ReturnType<Awaited<ReturnType<PDFDocumentProxy['getPage']>>['render']> | undefined
  cleanup(() => { active = false; task?.cancel() })
  const pageNumber = Math.min(document.numPages, Math.max(1, number))
  if (number !== pageNumber) {
    emit('page', pageNumber)
    return
  }
  loading.value = true
  error.value = ''
  try {
    const page = await document.getPage(pageNumber)
    await nextTick()
    if (!canvas.value || !active) return
    const natural = page.getViewport({ scale: 1 })
    const viewport = page.getViewport({ scale: Math.min(960 / natural.width, 1600 / natural.height) })
    canvas.value.width = Math.ceil(viewport.width)
    canvas.value.height = Math.ceil(viewport.height)
    task = page.render({ canvas: canvas.value, viewport, annotationMode: AnnotationMode.DISABLE })
    await task.promise
  } catch {
    if (active) error.value = '无法渲染此 PDF 页面。'
  } finally {
    if (active) loading.value = false
  }
})
watch([() => props.source, () => props.page, loading], ([source, page, busy]) => {
  if (source?.page === page && !busy) paper.value?.querySelector('span')?.scrollIntoView({ block: 'center', inline: 'nearest' })
}, { flush: 'post' })
</script>

<template>
  <aside class="note-pdf-pane" aria-label="原文对照">
    <header>
      <div><strong>原文对照</strong><small :title="documentName">{{ documentName }}</small></div>
      <RouterLink class="icon-btn" aria-label="在阅读器打开原文" title="在阅读器打开原文"
        :to="{ name: 'reader', params: { id: documentId }, query: { page, note: noteId, source: source?.id } }"><ArrowUpRight :size="17" /></RouterLink>
      <button type="button" class="icon-btn" aria-label="关闭原文对照" @click="emit('close')"><X :size="17" /></button>
    </header>
    <div class="note-pdf-scroll">
      <p v-if="error" class="error" role="alert">{{ error }} <button class="text-link" @click="retry++">重试</button></p>
      <p v-else-if="loading" class="muted" role="status">正在加载第 {{ page }} 页…</p>
      <div v-show="!error && !loading" ref="paper" class="note-pdf-sheet">
        <canvas ref="canvas" :aria-label="'原文第 ' + page + ' 页'"></canvas>
        <span v-for="(rect, index) in source?.page === page ? source.rects : []" :key="index" aria-hidden="true"
          :style="{ left: rect.x * 100 + '%', top: rect.y * 100 + '%', width: rect.width * 100 + '%', height: rect.height * 100 + '%' }"></span>
      </div>
    </div>
    <footer>
      <button type="button" class="icon-btn" aria-label="上一页原文" :disabled="page <= 1 || !pdf" @click="emit('page', page - 1)"><ChevronLeft :size="17" /></button>
      <span v-if="pdf">{{ page }} / {{ pdf.numPages }}</span>
      <button type="button" class="icon-btn" aria-label="下一页原文" :disabled="!pdf || page >= pdf.numPages" @click="emit('page', page + 1)"><ChevronRight :size="17" /></button>
    </footer>
  </aside>
</template>
