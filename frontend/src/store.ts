import { defineStore } from 'pinia'
import { ref } from 'vue'
import { api, json, message } from './api'
import type { DocumentRecord, FolderRecord, ProcessingTask } from './api'

export const useWorkspace = defineStore('workspace', () => {
  const draftScope = ref('')
  const documents = ref<DocumentRecord[]>([])
  const folders = ref<FolderRecord[]>([])
  const tasks = ref<ProcessingTask[]>([])
  const tasksError = ref('')
  const tasksLoading = ref(false)
  const tasksReady = ref(false)
  const libraryBrowse = ref({ search: '', tag: '', collection: 'all', order: 'recent', scrollTop: 0 })
  let documentRequest = 0
  let documentVersion = 0
  let taskVersion = 0
  let taskRequest: Promise<void> | undefined

  async function initialize() {
    const workspace = await api<{ draft_scope: string, legacy_draft_scope?: string }>('/workspace', { method: 'POST' })
    draftScope.value = workspace.draft_scope
    if (workspace.legacy_draft_scope) migrateNoteDrafts(workspace.legacy_draft_scope, workspace.draft_scope)
    void refreshTasks().catch(() => {})
    await refreshLibrary()
  }

  function migrateNoteDrafts(previousScope: string, currentScope: string) {
    const previousPrefix = `doclab:note-draft:${previousScope}:`
    const currentPrefix = `doclab:note-draft:${currentScope}:`
    try {
      for (const previousKey of Object.keys(localStorage).filter((key) => key.startsWith(previousPrefix))) {
        const currentKey = currentPrefix + previousKey.slice(previousPrefix.length)
        const draft = localStorage.getItem(previousKey)
        if (draft === null || localStorage.getItem(currentKey) !== null) continue
        localStorage.setItem(currentKey, draft)
        localStorage.removeItem(previousKey)
      }
    } catch { /* Browser storage may be unavailable or full. */ }
  }

  async function refreshDocuments() {
    const request = ++documentRequest
    let version: number
    let items: DocumentRecord[]
    do {
      version = documentVersion
      items = await api<DocumentRecord[]>('/documents?include_index=true')
      if (request !== documentRequest) return
    } while (version !== documentVersion)
    documents.value = items
  }

  async function refreshLibrary() {
    const [, groups] = await Promise.all([
      refreshDocuments(), api<FolderRecord[]>('/folders'),
    ])
    folders.value = groups
  }

  async function updateDocument(id: string, changes: Partial<Pick<DocumentRecord, 'name' | 'folder_id' | 'tags' | 'favorite'>>) {
    const result = await api<DocumentRecord>(`/documents/${id}`, json('PATCH', changes))
    documentVersion++
    documents.value = documents.value.map((doc) => doc.id === id ? { ...doc, ...result } : doc)
  }

  function rememberDocument(document: DocumentRecord) {
    if (documents.value.some(({ id }) => id === document.id)) return
    documentVersion++
    documents.value.unshift(document)
  }

  async function removeDocument(id: string) {
    await api(`/documents/${id}`, { method: 'DELETE' })
    documentVersion++
    documents.value = documents.value.filter((doc) => doc.id !== id)
  }

  function rememberTask(task: ProcessingTask) {
    const existing = tasks.value.findIndex(({ id }) => id === task.id)
    const previous = tasks.value[existing]
    const active = (status: ProcessingTask['status']) => status === 'queued' || status === 'running'
    if (previous && (!active(previous.status) && active(task.status) ||
      previous.status === 'running' && task.status === 'queued' ||
      previous.status === task.status && (previous.progress?.completed ?? 0) >= (task.progress?.completed ?? 0))) return
    taskVersion++
    if (existing === -1) tasks.value.unshift(task)
    else tasks.value.splice(existing, 1, task)
  }

  function refreshTasks() {
    if (taskRequest) return taskRequest
    tasksLoading.value = true
    taskRequest = (async () => {
      try {
        let version: number
        let records: ProcessingTask[]
        do {
          version = taskVersion
          records = await api<ProcessingTask[]>('/tasks')
        } while (version !== taskVersion)
        tasks.value = records
        tasksReady.value = true
        tasksError.value = ''
      } catch (cause) {
        tasksError.value = message(cause)
        throw cause
      } finally {
        taskRequest = undefined
        tasksLoading.value = false
      }
    })()
    return taskRequest
  }

  async function actOnTask(id: string, action: 'cancel' | 'retry') {
    const task = await api<ProcessingTask>('/tasks/' + encodeURIComponent(id) + '/' + action, { method: 'POST' })
    rememberTask(task)
    return task
  }

  return {
    draftScope, documents, folders, libraryBrowse, tasks, tasksError, tasksLoading, tasksReady, initialize, refreshLibrary, refreshDocuments,
    rememberDocument, updateDocument, removeDocument, refreshTasks, rememberTask, actOnTask,
  }
})
