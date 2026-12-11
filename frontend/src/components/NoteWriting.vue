<script setup lang="ts">
import { computed, nextTick, ref, shallowRef, watch } from 'vue'
import { SquarePen } from 'lucide-vue-next'
import { noteBlocks, noteMarkdown } from '../markdown'

type Entry = { start: number; end: number; leading?: string }
const body = defineModel<string>({ required: true })
const props = defineProps<{ mode: 'live' | 'source' | 'split' }>()
const field = ref<HTMLTextAreaElement>()
const entry = shallowRef<Entry>()
let previousSelection: { entry: Entry; start: number; end: number } | undefined
const beforeSource = computed(() => body.value.slice(0, entry.value?.start ?? body.value.length))
const afterSource = computed(() => entry.value ? body.value.slice(entry.value.end) : '')
const before = computed(() => noteBlocks(beforeSource.value))
const after = computed(() => noteBlocks(afterSource.value))
const preview = computed(() => props.mode === 'split' ? noteMarkdown.render(body.value) : '')

watch(() => props.mode, () => {
  entry.value = undefined
  previousSelection = undefined
})

function resizeField() {
  if (!field.value || props.mode !== 'live' || CSS.supports('field-sizing', 'content')) return
  field.value.style.height = 'auto'
  field.value.style.height = field.value.scrollHeight + 'px'
}

async function edit(start: number, end: number, caret = 0, selectionEnd = caret) {
  entry.value = { start, end }
  await nextTick()
  resizeField()
  field.value?.focus()
  field.value?.setSelectionRange(caret, selectionEnd)
}

function prepareTail() {
  const text = body.value
  const leading = text.trim() && !text.endsWith('\n\n') ? text.endsWith('\n') ? '\n' : '\n\n' : ''
  entry.value = { start: text.length, end: text.length, leading }
}

async function append() {
  prepareTail()
  await nextTick()
  resizeField()
  field.value?.focus()
  field.value?.setSelectionRange(0, 0)
}

function editBlock(event: MouseEvent, start: number, end: number) {
  if ((event.target as HTMLElement).closest('a') || window.getSelection()?.toString()) return
  void edit(start, end)
}

function input(event: Event) {
  const value = (event.target as HTMLTextAreaElement).value
  const block = entry.value
  if (props.mode !== 'live' || !block) {
    body.value = value
    return
  }
  const leading = value ? block.leading ?? '' : ''
  const start = block.start + leading.length
  body.value = body.value.slice(0, block.start) + leading + value + body.value.slice(block.end)
  entry.value = { start, end: start + value.length, leading: value ? undefined : block.leading }
  resizeField()
}

function endEdit() {
  if (entry.value && field.value) {
    previousSelection = { entry: entry.value, start: field.value.selectionStart, end: field.value.selectionEnd }
  }
  entry.value = undefined
  if (field.value) field.value.style.height = ''
}

function navigateBlock(event: KeyboardEvent) {
  const element = field.value
  const block = entry.value
  if (!element || !block || event.isComposing || event.shiftKey || event.altKey || event.ctrlKey || event.metaKey ||
      element.selectionStart !== element.selectionEnd) return
  const prior = before.value.at(-1)
  if (element.selectionStart === 0 && prior) {
    if (event.key === 'ArrowUp' || event.key === 'ArrowLeft' || event.key === 'Backspace' && block.start === body.value.length) {
      event.preventDefault()
      void edit(prior.start, prior.end, prior.end - prior.start)
    } else if (event.key === 'Backspace' && /^\n+$/.test(body.value.slice(prior.end, block.start))) {
      event.preventDefault()
      body.value = body.value.slice(0, prior.end) + body.value.slice(block.start)
      void edit(prior.start, prior.end + block.end - block.start, prior.end - prior.start)
    }
  } else if ((event.key === 'ArrowDown' || event.key === 'ArrowRight') && element.selectionEnd === element.value.length) {
    const next = after.value[0]
    if (!next) return
    event.preventDefault()
    void edit(block.end + next.start, block.end + next.end)
  }
}

async function insert(prefix: string, suffix: string, placeholder: string) {
  if (props.mode === 'live' && !entry.value) {
    const previous = previousSelection
    if (previous && !previous.entry.leading) await edit(previous.entry.start, previous.entry.end, previous.start, previous.end)
    else await append()
  }
  const element = field.value
  if (!element) return
  const start = element.selectionStart
  const end = element.selectionEnd
  const selected = element.value.slice(start, end) || placeholder
  const value = prefix + selected + suffix
  if (body.value.length - (end - start) + value.length + (entry.value?.leading?.length ?? 0) > 50_000) return
  element.setRangeText(value, start, end)
  input({ target: element } as unknown as Event)
  await nextTick()
  element.focus()
  element.setSelectionRange(start + prefix.length, start + prefix.length + selected.length)
}

defineExpose({ insert })
</script>

<template>
  <div v-if="mode === 'live'" class="note-live">
    <div v-for="block in before" :key="block.start" class="note-live-block markdown-body"
      @click="editBlock($event, block.start, block.end)">
      <div v-html="block.html"></div>
      <button type="button" class="note-edit-block" aria-label="编辑此段"
        @click.stop="edit(block.start, block.end)"><SquarePen :size="14" /></button>
    </div>
    <textarea ref="field" class="note-live-input"
      :value="entry ? body.slice(entry.start, entry.end) : ''"
      :maxlength="Math.max(0, 50000 - (entry ? body.length - (entry.end - entry.start) + (entry.leading?.length ?? 0) : body.length))"
      aria-label="笔记正文" :placeholder="body ? '继续写作…' : '开始记录你的想法…'" rows="1"
      @focus="!entry && prepareTail()" @input="input" @blur="endEdit" @keydown="navigateBlock"
      @keydown.ctrl.enter.prevent="append" @keydown.meta.enter.prevent="append" @keydown.esc.prevent="($event.target as HTMLTextAreaElement).blur()" />
    <div v-for="block in after" :key="entry!.end + block.start" class="note-live-block markdown-body"
      @click="editBlock($event, entry!.end + block.start, entry!.end + block.end)">
      <div v-html="block.html"></div>
      <button type="button" class="note-edit-block" aria-label="编辑此段"
        @click.stop="edit(entry!.end + block.start, entry!.end + block.end)"><SquarePen :size="14" /></button>
    </div>
  </div>
  <div v-else class="note-markdown-grid" :class="{ 'note-markdown-split': mode === 'split' }">
    <textarea ref="field" :value="body" maxlength="50000" aria-label="Markdown 正文" placeholder="在此编写 Markdown…" @input="input" />
    <div v-if="mode === 'split'" class="note-preview markdown-preview markdown-body" aria-label="Markdown 预览" v-html="preview"></div>
  </div>
</template>
