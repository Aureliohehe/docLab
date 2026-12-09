<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter, onBeforeRouteLeave, onBeforeRouteUpdate } from 'vue-router'
import { ArrowUpRight, Download, NotebookPen, Plus, Save, Search, Trash2 } from 'lucide-vue-next'
import { noteMarkdown } from '../markdown'
import { api, dateLabel, json, message } from '../api'
import type { NoteRecord } from '../api'
import { useWorkspace } from '../store'

type NoteSummary = Omit<NoteRecord, 'body'>
const route = useRoute()
const router = useRouter()
const store = useWorkspace()
const notes = ref<NoteSummary[]>([])
const loaded = ref<NoteRecord>()
const title = ref('')
const body = ref('')
const documentId = ref('')
const error = ref('')
const info = ref('')
const loading = ref(true)
const saving = ref(false)
const showSource = ref(true)
const showPreview = ref(true)
const search = ref('')
const selectedId = computed(() => typeof route.query.id === 'string' ? route.query.id : '')
const visibleNotes = computed(() => notes.value.filter((note) => (!route.query.document || note.document_id === route.query.document)
  && note.title.toLocaleLowerCase().includes(search.value.trim().toLocaleLowerCase())))
const html = computed(() => noteMarkdown.render(body.value))
const initialDocument = computed(() => typeof route.query.document === 'string' ? route.query.document : '')
const dirty = computed(() => title.value !== (loaded.value?.title ?? '') || body.value !== (loaded.value?.body ?? '')
  || documentId.value !== (loaded.value ? loaded.value.document_id ?? '' : initialDocument.value))
let generation = 0

function guard() {
  return !dirty.value || window.confirm('放弃尚未保存的笔记修改？')
}

function beforeUnload(event: BeforeUnloadEvent) {
  if (dirty.value) {
    event.preventDefault()
    event.returnValue = ''
  }
}

onBeforeRouteLeave(guard)
onBeforeRouteUpdate((to, from) => to.query.id === from.query.id && to.query.document === from.query.document || guard())
onMounted(() => window.addEventListener('beforeunload', beforeUnload))
onUnmounted(() => window.removeEventListener('beforeunload', beforeUnload))

function setDraft(item?: NoteRecord) {
  loaded.value = item
  title.value = item?.title ?? ''
  body.value = item?.body ?? ''
  documentId.value = item ? item.document_id ?? '' : initialDocument.value
}

async function refresh() {
  const run = ++generation
  error.value = ''
  info.value = ''
  loading.value = true
  try {
    const [items, current] = await Promise.all([
      api<NoteSummary[]>('/notes'),
      selectedId.value ? api<NoteRecord>(`/notes/${selectedId.value}`) : Promise.resolve(undefined),
    ])
    if (run !== generation) return
    notes.value = items
    setDraft(current)
  } catch (cause) {
    if (run === generation) error.value = message(cause)
  } finally {
    if (run === generation) loading.value = false
  }
}

watch(() => [route.query.id, route.query.document], refresh, { immediate: true })

async function save() {
  if (!title.value.trim() || saving.value) return
  error.value = ''
  saving.value = true
  const id = loaded.value?.id
  try {
    const result = await api<NoteRecord>(id ? `/notes/${id}` : '/notes', json(id ? 'PATCH' : 'POST', {
      title: title.value.trim(), body: body.value, document_id: documentId.value || null,
    }))
    setDraft(result)
    notes.value = [result, ...notes.value.filter((item) => item.id !== result.id)]
    if (!id) await router.replace({ name: 'notes', query: { id: result.id, document: route.query.document } })
    info.value = '笔记已保存。'
  } catch (cause) {
    error.value = message(cause)
  } finally {
    saving.value = false
  }
}

async function remove() {
  if (!loaded.value || !window.confirm('删除这篇笔记？')) return
  try {
    await api(`/notes/${loaded.value.id}`, { method: 'DELETE' })
    setDraft()
    await router.replace({ name: 'notes', query: { document: route.query.document } })
  } catch (cause) {
    error.value = message(cause)
  }
}

function exportNote() {
  const url = URL.createObjectURL(new Blob([body.value], { type: 'text/markdown;charset=utf-8' }))
  const link = document.createElement('a')
  link.href = url
  link.download = `${title.value.trim().replace(/[\\/:*?"<>|]/g, '-') || '笔记'}.md`
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
</script>

<template>
  <div class="page">
    <div class="page-head">
      <div><h1>知识笔记</h1></div>
      <RouterLink v-if="route.query.document" class="button" :to="{ name: 'notes' }">全部笔记</RouterLink>
    </div>
    <div class="notes-layout">
      <aside class="notes-list" aria-label="笔记列表">
        <RouterLink class="button" :to="{ name: 'notes', query: { document: route.query.document } }"><Plus :size="16" /> 新建笔记</RouterLink>
        <label class="input-icon"><Search :size="15" /><input v-model="search" type="search" placeholder="搜索笔记标题" aria-label="搜索笔记标题" /></label>
        <p v-if="!visibleNotes.length && !loading" class="muted">{{ search.trim() ? '没有匹配的笔记。' : '暂无笔记。' }}</p>
        <RouterLink v-for="note in visibleNotes" :key="note.id" class="note-link" :class="{ selected: note.id === selectedId }"
          :to="{ name: 'notes', query: { id: note.id, document: route.query.document } }">
          <NotebookPen :size="16" /><span><strong>{{ note.title }}</strong><small>{{ dateLabel(note.updated_at) }}</small></span>
        </RouterLink>
      </aside>
      <section class="note-editor">
        <p v-if="error" class="error" role="alert">{{ error }}</p>
        <p v-if="loading" class="muted" role="status">正在读取笔记…</p>
        <template v-else>
          <form class="note-form" @submit.prevent="save">
            <div class="note-fields">
              <label class="field">笔记标题<input v-model="title" required maxlength="120" placeholder="输入标题" /></label>
              <label class="field">关联文档<select v-model="documentId" aria-label="关联文档"><option value="">无关联文档</option><option v-for="document in store.documents" :key="document.id" :value="document.id">{{ document.name }}</option></select></label>
            </div>
            <div class="note-actions">
              <button class="button primary" :disabled="saving || !title.trim()"><Save :size="16" /> 保存笔记</button>
              <button type="button" class="button" :disabled="!body.trim()" @click="exportNote"><Download :size="16" /> 导出 Markdown</button>
              <RouterLink v-if="documentId" :to="{ name: 'reader', params: { id: documentId } }" class="button">打开原文 <ArrowUpRight :size="15" /></RouterLink>
              <button v-if="loaded" type="button" class="icon-btn danger-icon" aria-label="删除笔记" @click="remove"><Trash2 :size="17" /></button>
              <span v-if="dirty || info" class="muted" role="status">{{ dirty ? '有未保存的修改' : info }}</span>
            </div>
            <div class="note-actions note-views">
              <button type="button" class="button" :aria-pressed="showSource" :class="{ selected: showSource }" :disabled="showSource && !showPreview" @click="showSource = !showSource">编辑</button>
              <button type="button" class="button" :aria-pressed="showPreview" :class="{ selected: showPreview }" :disabled="showPreview && !showSource" @click="showPreview = !showPreview">预览</button>
            </div>
            <div class="note-panes">
              <textarea v-if="showSource" v-model="body" maxlength="50000" aria-label="Markdown 正文" placeholder="在此编写 Markdown…" />
              <div v-if="showPreview" class="markdown-preview markdown-body" aria-label="Markdown 预览">
                <p v-if="!html" class="muted">预览随输入更新。</p>
                <div v-else v-html="html"></div>
              </div>
            </div>
          </form>
        </template>
      </section>
    </div>
  </div>
</template>
