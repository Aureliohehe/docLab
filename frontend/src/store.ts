import { defineStore } from 'pinia'
import { ref } from 'vue'
import { api, json } from './api'
import type { DocumentRecord, FolderRecord, ProcessingTask } from './api'

export const useWorkspace = defineStore('workspace', () => {
  const documents = ref<DocumentRecord[]>([])
  const folders = ref<FolderRecord[]>([])
  const tasks = ref<ProcessingTask[]>([])
  let documentRequest = 0
  let documentVersion = 0

  async function initialize() {
    await api('/workspace', { method: 'POST' })
    await Promise.all([refreshLibrary(), refreshTasks()])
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

  async function refreshTasks() {
    tasks.value = await api<ProcessingTask[]>('/tasks')
  }

  return { documents, folders, tasks, initialize, refreshLibrary, refreshDocuments, rememberDocument, updateDocument, removeDocument, refreshTasks }
})
