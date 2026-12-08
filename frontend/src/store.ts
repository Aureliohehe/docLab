import { defineStore } from 'pinia'
import { ref } from 'vue'
import { api, json } from './api'
import type { DocumentRecord, FolderRecord, ProcessingTask } from './api'

export const useWorkspace = defineStore('workspace', () => {
  const documents = ref<DocumentRecord[]>([])
  const folders = ref<FolderRecord[]>([])
  const tasks = ref<ProcessingTask[]>([])

  async function initialize() {
    await api('/workspace', { method: 'POST' })
    await Promise.all([refreshLibrary(), refreshTasks()])
  }

  async function refreshLibrary() {
    const [items, groups] = await Promise.all([
      api<DocumentRecord[]>('/documents'), api<FolderRecord[]>('/folders'),
    ])
    documents.value = items
    folders.value = groups
  }

  async function updateDocument(id: string, changes: Partial<Pick<DocumentRecord, 'name' | 'folder_id' | 'tags' | 'favorite'>>) {
    const result = await api<DocumentRecord>(`/documents/${id}`, json('PATCH', changes))
    documents.value = documents.value.map((doc) => doc.id === id ? result : doc)
  }

  async function removeDocument(id: string) {
    await api(`/documents/${id}`, { method: 'DELETE' })
    documents.value = documents.value.filter((doc) => doc.id !== id)
  }

  async function refreshTasks() {
    tasks.value = await api<ProcessingTask[]>('/tasks')
  }

  return { documents, folders, tasks, initialize, refreshLibrary, updateDocument, removeDocument, refreshTasks }
})
