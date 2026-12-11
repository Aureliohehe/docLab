<script setup lang="ts">
import { computed, onUnmounted, ref, shallowRef, useId, watch } from 'vue'
import type { PDFDocumentLoadingTask, PDFDocumentProxy } from 'pdfjs-dist/legacy/build/pdf.mjs'
import { ChevronLeft, ChevronRight, RotateCw, Scissors } from 'lucide-vue-next'
import type { DocumentRecord, Operation } from '../api'
import { formatPages, range } from '../toolPages'
import PageThumbnail from './PageThumbnail.vue'

const props = withDefaults(defineProps<{
  doc: DocumentRecord
  operation: Operation
  groups: number[][]
  angle: number
  disabled: boolean
  browse?: boolean
}>(), { browse: true })
const emit = defineEmits<{ pages: [pages: number[]]; ranges: [ranges: string] }>()
const pdf = shallowRef<PDFDocumentProxy>()
const loadFailed = ref(false)
const strip = computed(() => ['split', 'rotate', 'extract', 'png'].includes(props.operation))
const sourcePage = ref(1)
watch([() => props.doc.id, () => props.groups[0]?.[0]], ([, first]) => { sourcePage.value = first ?? 1 }, { immediate: true })
const sourcePreview = computed(() => props.browse ? sourcePage.value : props.groups[0]?.[0] ?? 1)
let anchor: number | undefined
const headingId = useId()
const grid = ref<HTMLOListElement>()
const batchSize = 48
const batch = ref(0)
const firstVisible = computed(() => batch.value * batchSize + 1)
const lastVisible = computed(() => Math.min(props.doc.pages, (batch.value + 1) * batchSize))
const visiblePages = computed(() => range(firstVisible.value, lastVisible.value))
const pages = computed(() => range(1, props.doc.pages))

function stepBatch(delta: number) {
  batch.value += delta
  grid.value?.scrollTo({ top: 0 })
}

watch(() => props.doc.id, () => { batch.value = 0 })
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

function choosePages(values: number[]) {
  anchor = undefined
  emit('pages', values)
}

function togglePage(page: number, event: MouseEvent) {
  const selected = pageOrder.value.has(page)
  if (props.operation === 'png') {
    emit('ranges', selected ? '' : String(page))
    return
  }
  const values = [...pageOrder.value.keys()]
  if (event.shiftKey && anchor !== undefined) {
    const between = range(Math.min(anchor, page), Math.max(anchor, page))
    if (page < anchor) between.reverse()
    emit('pages', [...values, ...between.filter((value) => !pageOrder.value.has(value))])
  } else {
    anchor = page
    emit('pages', selected ? values.filter((value) => value !== page) : [...values, page])
  }
}

function invert() {
  choosePages(pages.value.filter((page) => !pageOrder.value.has(page)))
}

function toggleCut(page: number) {
  const next = cuts.value.includes(page) ? cuts.value.filter((value) => value !== page) : [...cuts.value, page].sort((a, b) => a - b)
  const endpoints = [0, ...next, props.doc.pages]
  emit('ranges', endpoints.slice(1).map((last, index) => formatPages(range(endpoints[index] + 1, last))).join(','))
}
</script>

<template>
  <section class="tool-page-editor" :aria-labelledby="headingId">
    <div class="tool-editor-heading">
      <div>
        <h2 :id="headingId">{{ operation === 'split' ? '分割点' : strip ? '页面预览' : '来源预览' }}</h2>
        <p v-if="operation === 'split'">点击剪刀在两页之间设分割点，也可在右侧指定范围。</p>
        <p v-else-if="operation === 'extract'">点击决定输出顺序，按住 Shift 可添加连续页。</p>
        <p v-else-if="operation === 'rotate'">所选页面即时旋转。按住 Shift 可添加连续页。</p>
        <p v-else-if="operation === 'png'">选中要导出为图片的一页。</p>
      </div>
      <div v-if="operation === 'extract' || operation === 'rotate'" class="tool-selection-actions" role="group" aria-label="批量选页">
        <button type="button" class="button" :disabled="disabled" @click="choosePages(pages)">全选</button>
        <button type="button" class="button" :disabled="disabled" @click="invert">反选</button>
        <button type="button" class="button" :disabled="disabled || !pageOrder.size" @click="choosePages([])">清空</button>
      </div>
    </div>
    <p v-if="loadFailed" class="error" role="alert">暂时无法生成缩略图。<button type="button" class="text-link" @click="load">重试</button></p>
    <p v-else-if="!pdf" class="muted tool-preview-loading" role="status">正在加载页面预览…</p>
    <div v-if="strip && doc.pages > batchSize" class="tool-preview-paging tool-grid-paging">
      <button class="icon-btn" type="button" aria-label="上一组页面" :disabled="batch === 0" @click="stepBatch(-1)"><ChevronLeft :size="17" /></button>
      <span aria-live="polite">第 {{ firstVisible }}–{{ lastVisible }} 页 / 共 {{ doc.pages }} 页</span>
      <button class="icon-btn" type="button" aria-label="下一组页面" :disabled="lastVisible === doc.pages" @click="stepBatch(1)"><ChevronRight :size="17" /></button>
    </div>
    <ol v-if="strip" ref="grid" class="tool-page-grid" :aria-label="operation === 'split' ? '拆分页面预览' : '页面缩略图选择'">
      <li v-for="page in visiblePages" :key="page" class="tool-page-cell">
        <div v-if="operation === 'split'" class="tool-page-tile split-page-tile">
          <span class="tool-thumbnail-surface"><PageThumbnail v-if="pdf" :key="doc.id" :pdf="pdf" :page="page" /></span>
          <span>第 {{ page }} 页</span>
        </div>
        <button v-else type="button" class="tool-page-tile" :aria-label="'第 ' + page + ' 页'"
          :aria-pressed="pageOrder.has(page)" :disabled="disabled" @click="togglePage(page, $event)">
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
      <PageThumbnail v-if="pdf" :key="doc.id + ':' + sourcePreview" :pdf="pdf" :page="sourcePreview" />
      <div class="tool-preview-paging">
        <button v-if="browse" class="icon-btn" type="button" :disabled="!pdf || sourcePage <= 1"
          aria-label="预览上一页" @click="sourcePage--"><ChevronLeft :size="17" /></button>
        <span class="muted" aria-live="polite">第 {{ sourcePreview }} / {{ doc.pages }} 页</span>
        <button v-if="browse" class="icon-btn" type="button" :disabled="!pdf || sourcePage >= doc.pages"
          aria-label="预览下一页" @click="sourcePage++"><ChevronRight :size="17" /></button>
      </div>
    </div>
  </section>
</template>
