<script setup lang="ts">
import { computed, onUnmounted, ref, shallowRef, watch } from 'vue'
import type { PDFDocumentLoadingTask, PDFDocumentProxy } from 'pdfjs-dist/legacy/build/pdf.mjs'
import { RotateCw, Scissors } from 'lucide-vue-next'
import type { DocumentRecord, Operation } from '../api'
import { formatPages, range } from '../toolPages'
import PageThumbnail from './PageThumbnail.vue'

const props = defineProps<{
  doc: DocumentRecord
  operation: Operation
  groups: number[][]
  angle: number
  disabled: boolean
}>()
const emit = defineEmits<{ pages: [pages: number[]]; split: [ranges: string] }>()
const pdf = shallowRef<PDFDocumentProxy>()
const loadFailed = ref(false)
const strip = computed(() => ['split', 'rotate', 'extract'].includes(props.operation))
const pages = computed(() => range(1, props.doc.pages))
const pageOrder = computed(() => {
  const order = new Map<number, number>()
  props.groups.flat().forEach((page, index) => {
    if (!order.has(page)) order.set(page, index + 1)
  })
  return order
})
const cuts = computed(() => {
  let expected = 1
  for (const page of props.groups.flat()) {
    if (page !== expected++) return []
  }
  if (expected !== props.doc.pages + 1) return []
  return props.groups.slice(0, -1).map((group) => group.at(-1)!)
})
let loadingTask: PDFDocumentLoadingTask | undefined
let generation = 0

async function load() {
  const request = ++generation
  void loadingTask?.destroy().catch(() => {})
  pdf.value = undefined
  loadFailed.value = false
  let timer: ReturnType<typeof setTimeout> | undefined
  try {
    const { openPdf } = await import('../pdf')
    if (request !== generation) return
    const task = openPdf(props.doc.id, true)
    loadingTask = task
    timer = setTimeout(() => { void task.destroy().catch(() => {}) }, 12000)
    const result = await task.promise
    if (request === generation) pdf.value = result
  } catch {
    if (request === generation) loadFailed.value = true
  } finally { clearTimeout(timer) }
}

watch(() => props.doc.id, load, { immediate: true })
onUnmounted(() => {
  generation++
  void loadingTask?.destroy().catch(() => {})
})

function togglePage(page: number) {
  const values = [...pageOrder.value.keys()]
  emit('pages', pageOrder.value.has(page) ? values.filter((value) => value !== page) : [...values, page])
}

function invert() {
  emit('pages', pages.value.filter((page) => !pageOrder.value.has(page)))
}

function toggleCut(page: number) {
  const next = cuts.value.includes(page) ? cuts.value.filter((value) => value !== page) : [...cuts.value, page].sort((a, b) => a - b)
  const endpoints = [0, ...next, props.doc.pages]
  emit('split', endpoints.slice(1).map((last, index) => formatPages(range(endpoints[index] + 1, last))).join(','))
}
</script>

<template>
  <section class="tool-page-editor" aria-labelledby="page-editor-heading">
    <div class="tool-editor-heading">
      <div>
        <h2 id="page-editor-heading">{{ operation === 'split' ? '分割点' : strip ? '页面预览' : '来源预览' }}</h2>
        <p v-if="operation === 'split'">点击剪刀在两页之间设分割点，也可在右侧指定范围。</p>
        <p v-else-if="operation === 'extract'">按输出顺序点击缩略图，角标显示先后顺序。</p>
        <p v-else-if="operation === 'rotate'">所选页面会按右侧角度即时预览。</p>
      </div>
      <div v-if="operation === 'extract' || operation === 'rotate'" class="tool-selection-actions" role="group" aria-label="批量选页">
        <button type="button" class="button" :disabled="disabled" @click="emit('pages', pages)">全选</button>
        <button type="button" class="button" :disabled="disabled" @click="invert">反选</button>
        <button type="button" class="button" :disabled="disabled || !pageOrder.size" @click="emit('pages', [])">清空</button>
      </div>
    </div>
    <p v-if="loadFailed" class="error" role="alert">暂时无法生成缩略图。<button type="button" class="text-link" @click="load">重试</button></p>
    <p v-else-if="!pdf" class="muted tool-preview-loading" role="status">正在加载页面预览…</p>
    <ol v-if="strip" class="tool-page-grid" :aria-label="operation === 'split' ? '拆分页面预览' : '页面缩略图选择'">
      <li v-for="page in pages" :key="page" class="tool-page-cell">
        <div v-if="operation === 'split'" class="tool-page-tile split-page-tile">
          <span class="tool-thumbnail-surface"><PageThumbnail v-if="pdf" :key="doc.id" :pdf="pdf" :page="page" /></span>
          <span>第 {{ page }} 页</span>
        </div>
        <button v-else type="button" class="tool-page-tile" :aria-label="'第 ' + page + ' 页'"
          :aria-pressed="pageOrder.has(page)" :disabled="disabled" @click="togglePage(page)">
          <span class="tool-thumbnail-surface">
            <PageThumbnail v-if="pdf" :key="doc.id" :pdf="pdf" :page="page"
              :style="operation === 'rotate' && pageOrder.has(page) ? { transform: 'rotate(' + angle + 'deg)' } : undefined" />
            <span v-if="operation === 'extract' && pageOrder.has(page)" class="tool-selection-index" :title="'输出顺序 ' + pageOrder.get(page)">{{ pageOrder.get(page) }}</span>
            <RotateCw v-if="operation === 'rotate' && pageOrder.has(page)" class="tool-rotate-marker" :size="13" />
          </span>
          <span>第 {{ page }} 页</span>
        </button>
        <button v-if="operation === 'split' && page < doc.pages" type="button" class="tool-cut"
          :class="{ 'tool-cut-active': cuts.includes(page) }" :aria-label="'在第 ' + page + ' 页后分割'"
          :aria-pressed="cuts.includes(page)" :disabled="disabled || cuts.length >= 19 && !cuts.includes(page)"
          @click="toggleCut(page)"><Scissors :size="14" /></button>
      </li>
    </ol>
    <div v-else class="tool-source-preview">
      <PageThumbnail v-if="pdf" :key="doc.id + ':' + (groups[0]?.[0] ?? 1)" :pdf="pdf" :page="groups[0]?.[0] ?? 1" />
      <span class="muted">第 {{ groups[0]?.[0] ?? 1 }} / {{ doc.pages }} 页</span>
    </div>
  </section>
</template>
