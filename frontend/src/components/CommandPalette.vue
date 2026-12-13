<script setup lang="ts">
import { computed, inject, nextTick, ref, watch } from 'vue'
import type { Component } from 'vue'
import { useRouter } from 'vue-router'
import type { RouteLocationRaw } from 'vue-router'
import { ArrowUpFromLine, BookOpen, FileText, Moon, NotebookPen, Plus, Search, SearchX, Sun, X } from 'lucide-vue-next'
import { api } from '../api'
import type { NoteSummary } from '../api'
import { useWorkspace } from '../store'
import { readingPosition } from '../reading'
import { dark, toggleTheme } from '../theme'
import { operations, tools } from '../tools'
import { workspaceNavigation } from '../workspaceNavigation'
import '../commandPalette.css'

const open = defineModel<boolean>('open', { required: true })
const panel = ref<HTMLDialogElement>()
const field = ref<HTMLInputElement>()
const results = ref<HTMLElement>()
const query = ref('')
const activeId = ref<string>()
const notes = ref<NoteSummary[]>([])
const notesState = ref<'loading' | 'ready' | 'error'>('loading')
const request = ref(0)
const store = useWorkspace()
const router = useRouter()
const upload = inject<() => void>('open-upload')!
type Command = {
  id: string
  label: string
  context?: string
  icon: Component
  target: RouteLocationRaw | (() => void)
  terms?: string
}

const normalize = (value: string) => value.normalize('NFKC').toLocaleLowerCase()
const search = computed(() => normalize(query.value.trim()))
const builtIn = computed<Command[]>(() => [
  { id: 'library-search', label: '搜索资料库', icon: Search, terms: '文档 PDF', target: { name: 'library', query: { focus: 'search', q: query.value.trim() || undefined } } },
  { id: 'upload', label: '导入 PDF', icon: ArrowUpFromLine, terms: '上传 文档', target: upload },
  { id: 'new-note', label: '新建笔记', icon: Plus, terms: '创建 写作', target: { name: 'notes', query: { draft: '1' } } },
  ...workspaceNavigation.map((item) => ({ id: item.name, label: item.label, context: '前往', icon: item.icon, target: item.path })),
  ...operations.map((op) => ({ id: 'tool-' + op, label: tools[op].name, context: '工具', icon: tools[op].icon, target: { name: 'tools', query: { op } } })),
  { id: 'theme', label: dark.value ? '切换浅色' : '切换深色', icon: dark.value ? Sun : Moon, terms: '主题 外观', target: toggleTheme },
])

const documents = computed(() => (open.value ? store.documents : []).map((doc) => ({ doc, ...readingPosition(doc.id) }))
  .sort((a, b) => b.opened - a.opened))
const commands = computed<Command[]>(() => {
  const input = search.value
  const docs: Command[] = (input
    ? documents.value.filter(({ doc }) => normalize([doc.name, ...doc.tags].join(' ')).includes(input)).slice(0, 8)
    : documents.value.filter(({ opened }) => opened > 0).slice(0, 4))
    .map(({ doc, page }) => ({
      id: 'document-' + doc.id, label: doc.name, context: page ? `第 ${page} 页` : 'PDF',
      icon: input ? FileText : BookOpen, target: { name: 'reader', params: { id: doc.id } },
    }))
  if (!input) return [...builtIn.value.slice(0, 3), ...docs, ...builtIn.value.slice(3)]
  const matchedNotes: Command[] = notes.value.filter((item) => normalize([item.title, ...item.tags, item.excerpt].join(' ')).includes(input))
    .slice(0, 8).map((item) => ({
      id: 'note-' + item.id, label: item.title || '无标题笔记', context: '笔记', icon: NotebookPen,
      target: { name: 'notes', query: { id: item.id } },
    }))
  return [...docs, ...matchedNotes, ...builtIn.value.filter((item) => normalize([item.label, item.terms, item.context].join(' ')).includes(input))]
})
const selected = computed(() => commands.value.find((command) => command.id === activeId.value) ?? commands.value[0])
const feedback = computed(() => {
  if (!search.value) return ''
  if (notesState.value === 'loading') return '正在搜索笔记…'
  if (notesState.value === 'error') return '暂时无法搜索笔记。'
  return commands.value.length ? '' : '没有匹配的文档、笔记或命令。'
})

watch(open, async (shown) => {
  if (!shown) {
    panel.value?.close()
    return
  }
  query.value = ''
  activeId.value = undefined
  await nextTick()
  if (open.value && panel.value && !panel.value.open) {
    panel.value.showModal()
    field.value?.focus()
  }
})
watch(search, () => {
  activeId.value = undefined
  results.value?.scrollTo(0, 0)
})
watch([open, request], async ([shown], _, onCleanup) => {
  if (!shown) return
  const controller = new AbortController()
  onCleanup(() => controller.abort())
  notes.value = []
  notesState.value = 'loading'
  try {
    const items = await api<NoteSummary[]>('/notes', { signal: controller.signal })
    if (controller.signal.aborted) return
    notes.value = items
    notesState.value = 'ready'
  } catch {
    if (!controller.signal.aborted) notesState.value = 'error'
  }
})

function close() {
  panel.value?.close()
  open.value = false
}

function clearQuery() {
  query.value = ''
  field.value?.focus()
}

function retryNotes() {
  field.value?.focus()
  request.value++
}

async function execute(command: Command) {
  close()
  if (typeof command.target === 'function') {
    command.target()
    return
  }
  await router.push(command.target)
  if (command.id === 'library-search' && router.currentRoute.value.name === 'library') {
    document.querySelector<HTMLInputElement>('#library-search')?.focus()
  }
}

function keyboard(event: KeyboardEvent) {
  if (event.isComposing || event.keyCode === 229) return
  if (event.key === 'Enter' && selected.value) {
    event.preventDefault()
    execute(selected.value)
  } else if ((event.key === 'ArrowDown' || event.key === 'ArrowUp') && commands.value.length) {
    event.preventDefault()
    const delta = event.key === 'ArrowDown' ? 1 : -1
    const current = selected.value ? commands.value.indexOf(selected.value) : 0
    const next = (current + delta + commands.value.length) % commands.value.length
    activeId.value = commands.value[next].id
    results.value?.children[next]?.scrollIntoView({ block: 'nearest' })
  }
}
</script>

<template>
  <dialog ref="panel" class="command-palette" aria-labelledby="command-title" @cancel.prevent="close"
    @click.self="close">
    <div class="command-content">
      <h2 id="command-title" class="sr-only">全局命令面板</h2>
      <div class="command-field">
        <Search :size="19" aria-hidden="true" />
        <input ref="field" v-model="query" role="combobox" autocomplete="off" spellcheck="false"
          aria-label="搜索文档、笔记和命令" aria-controls="command-results" aria-autocomplete="list"
          :aria-expanded="commands.length > 0" :aria-activedescendant="selected ? 'command-' + selected.id : undefined"
          placeholder="搜索文档、笔记和命令…" @keydown="keyboard" />
        <button v-if="query" class="command-clear" type="button" @click="clearQuery">清空</button>
        <button class="icon-btn" type="button" aria-label="关闭命令面板" title="关闭命令面板" @click="close"><X :size="16" /></button>
      </div>
      <ul v-show="commands.length" id="command-results" ref="results" class="command-results" role="listbox" aria-label="搜索结果">
        <li v-for="command in commands" :id="'command-' + command.id" :key="command.id" role="option"
          :aria-selected="command.id === selected?.id" @mousedown.prevent @click="execute(command)">
          <component :is="command.icon" :size="17" aria-hidden="true" />
          <span :title="command.label">{{ command.label }}</span>
          <small v-if="command.context">{{ command.context }}</small>
        </li>
      </ul>
      <div :class="{ 'command-feedback': feedback, 'command-empty': !commands.length }">
        <SearchX v-if="!commands.length && notesState === 'ready'" :size="22" aria-hidden="true" />
        <p role="status">{{ feedback }}</p>
        <button v-if="search && notesState === 'error'" type="button" class="text-link" @click="retryNotes">重试</button>
      </div>
      <footer class="command-help"><span><kbd>↑</kbd> <kbd>↓</kbd> 选择</span><span><kbd>Enter</kbd> 打开</span><span><kbd>Esc</kbd> 关闭</span></footer>
    </div>
  </dialog>
</template>
