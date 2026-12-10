<script setup lang="ts">
import { computed, nextTick, ref, shallowRef, watch } from 'vue'
import { SquarePen } from 'lucide-vue-next'
import { noteBlocks, noteMarkdown } from '../markdown'

const body = defineModel<string>({ required: true })
const props = defineProps<{ mode: 'live' | 'source' | 'split' }>()
const field = ref<HTMLTextAreaElement>()
const entry = shallowRef<{ start: number, end: number }>()
const before = computed(() => entry.value ? noteBlocks(body.value.slice(0, entry.value.start)) : noteBlocks(body.value))
const after = computed(() => entry.value ? noteBlocks(body.value.slice(entry.value.end), entry.value.end) : [])
const preview = computed(() => props.mode === 'split' ? noteMarkdown.render(body.value) : '')
watch(() => props.mode, () => { entry.value = undefined })

function resizeField() {
  if (!field.value || props.mode !== 'live') return
  field.value.style.height = 'auto'
  field.value.style.height = field.value.scrollHeight + 'px'
}

async function edit(start: number, end: number, caret = 0) {
  entry.value = { start, end }
  await nextTick()
  resizeField()
  field.value?.focus()
  field.value?.setSelectionRange(caret, caret)
}

function editBlock(event: MouseEvent, start: number, end: number) {
  if ((event.target as HTMLElement).closest('a') || window.getSelection()?.toString()) return
  void edit(start, end)
}

function input(event: Event) {
  const value = (event.target as HTMLTextAreaElement).value
  const block = entry.value
  if (props.mode === 'live' && block) {
    body.value = body.value.slice(0, block.start) + value + body.value.slice(block.end)
    entry.value = { start: block.start, end: block.start + value.length }
    resizeField()
  } else {
    body.value = value
  }
}

async function append() {
  const gap = body.value.trim() && !body.value.endsWith('\n\n') ? body.value.endsWith('\n') ? '\n' : '\n\n' : ''
  if (body.value.length + gap.length > 50_000) return
  body.value += gap
  await edit(body.value.length, body.value.length)
}

async function insert(prefix: string, suffix: string, placeholder: string) {
  if (props.mode === 'live' && !entry.value) await append()
  const element = field.value
  if (!element) return
  const start = element.selectionStart
  const end = element.selectionEnd
  const selected = element.value.slice(start, end) || placeholder
  const value = prefix + selected + suffix
  if (body.value.length - (end - start) + value.length > 50_000) return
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
    <textarea v-if="entry || !body" ref="field" class="note-live-input"
      :value="entry ? body.slice(entry.start, entry.end) : ''"
      :maxlength="50000 - (entry ? body.length - (entry.end - entry.start) : 0)"
      aria-label="笔记正文" placeholder="开始记录你的想法…" rows="2"
      @focus="!entry && edit(0, 0)" @input="input" @blur="entry = undefined"
      @keydown.ctrl.enter.prevent="append" @keydown.meta.enter.prevent="append" @keydown.esc.prevent="($event.target as HTMLTextAreaElement).blur()" />
    <div v-for="block in after" :key="block.start" class="note-live-block markdown-body"
      @click="editBlock($event, block.start, block.end)">
      <div v-html="block.html"></div>
      <button type="button" class="note-edit-block" aria-label="编辑此段"
        @click.stop="edit(block.start, block.end)"><SquarePen :size="14" /></button>
    </div>
    <button v-if="body" class="text-link note-add-block" type="button" @click="append">＋ 添加段落</button>
  </div>
  <div v-else class="note-markdown-grid" :class="{ 'note-markdown-split': mode === 'split' }">
    <textarea ref="field" :value="body" maxlength="50000" aria-label="Markdown 正文" placeholder="在此编写 Markdown…" @input="input" />
    <div v-if="mode === 'split'" class="note-preview markdown-preview markdown-body" aria-label="Markdown 预览" v-html="preview"></div>
  </div>
</template>
