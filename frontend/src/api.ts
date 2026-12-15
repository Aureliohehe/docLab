export interface DocumentRecord {
  id: string
  name: string
  size: number
  pages: number
  favorite: boolean
  folder_id: string | null
  tags: string[]
  created_at: string
  index?: Pick<IndexStatus, 'status' | 'chunk_count' | 'method'> | null
}

export interface FolderRecord {
  id: string
  name: string
}

export type Operation = 'merge' | 'split' | 'rotate' | 'extract' | 'text' | 'markdown' | 'png'

export type TaskStatus = 'queued' | 'running' | 'succeeded' | 'failed' | 'cancelled'
export type TaskSource = Pick<DocumentRecord, 'id' | 'name' | 'pages' | 'size'>

export interface ProcessingTask {
  id: string
  operation: Operation | 'index' | 'ocr' | 'research'
  document_id: string | null
  research_field?: string
  source_ids?: string[]
  source_documents?: TaskSource[]
  status: TaskStatus
  error: string | null
  created_at: string
  started_at?: string | null
  finished_at?: string | null
  progress?: { completed: number; total: number } | null
  result?: {
    research_id?: string
    research_current?: string
    research_stage?: number
    papers?: number
    imported?: number
    processed_pages?: number
    text_pages?: number
    index_chunks?: number
    ocr_pages?: number
    output_pages?: number[]
  } | null
  artifacts: { id: string; name: string; size: number }[]
}

export interface ProcessingTaskDetails extends ProcessingTask {
  details: { groups: number[][]; angle: number | null; language: string | null; retry_of: string | null }
}

export class ApiError extends Error {
  constructor(message: string, public code: string) {
    super(message)
  }
}

async function requestApi(path: string, init?: RequestInit): Promise<Response> {
  try {
    return await fetch('/api' + path, init)
  } catch (error) {
    if (init?.signal?.aborted) throw error
    throw new ApiError('无法连接到 Noema 服务，请重试。', 'network_error')
  }
}

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await requestApi(path, init)
  if (response.status === 204) return undefined as T
  const payload = await response.json().catch(() => null)
  if (!response.ok || !payload || !('data' in payload)) {
    throw new ApiError(payload?.error?.message || '请求失败，请重试。', payload?.error?.code || 'request_error')
  }
  return payload.data as T
}

export function json(method: string, value: unknown): RequestInit {
  return { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(value) }
}

export function uploadDocument(file: File, onProgress: (percent: number) => void) {
  return new Promise<DocumentRecord>((resolve, reject) => {
    const body = new FormData()
    body.append('file', file)
    const request = new XMLHttpRequest()
    request.open('POST', '/api/documents')
    request.responseType = 'json'
    request.upload.onprogress = (event) => {
      if (event.lengthComputable) onProgress(Math.round(event.loaded / event.total * 100))
    }
    request.onerror = () => reject(new ApiError('上传连接已断开，请重试。', 'network_error'))
    request.onload = () => {
      if (request.status === 201 && request.response?.data) resolve(request.response.data)
      else reject(new ApiError(request.response?.error?.message || '上传失败，请重试。',
        request.response?.error?.code || 'upload_error'))
    }
    request.send(body)
  })
}

export const message = (error: unknown) => error instanceof Error ? error.message : '出现错误，请重试。'
export const fileUrl = (id: string, download = false) => `/api/documents/${id}/file${download ? '?download=true' : ''}`
export const artifactUrl = (id: string, download = true) => `/api/artifacts/${id}/file${download ? '' : '?download=false'}`
export const dateLabel = (date: string) => new Intl.DateTimeFormat('zh-CN', {
  month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit',
}).format(new Date(date))
export const sizeLabel = (size: number) => size >= 1024 ** 2
  ? `${(size / 1024 ** 2).toFixed(1)} MB`
  : `${Math.max(1, Math.round(size / 1024))} KB`

export interface Evidence {
  id: string
  chunk_id: string
  page_number: number
  content: string
}

export interface IndexStatus {
  status: 'missing' | ProcessingTask['status']
  error: string | null
  chunk_count: number
  indexed_at: string | null
  method: 'index' | 'ocr' | null
}

export interface AnalysisInput {
  question: string
  mode: 'question' | 'summary' | 'explain' | 'translate'
  page: number | null
  conversation_id?: string
  selected_text?: string
  target_language?: '中文' | 'English'
}

export type AnalysisEvent =
  | { kind: 'delta'; text: string }
  | ({ kind: 'citation' } & Evidence)
  | { kind: 'coverage'; sent_chunks: number; total_chunks: number }
  | { kind: 'empty' | 'error'; message: string }
  | { kind: 'done'; answer_id?: string; conversation_id?: string }

export async function streamAnalysis(id: string, input: AnalysisInput, destination: string, signal: AbortSignal,
  onEvent: (event: AnalysisEvent) => void, revision?: string) {
  const response = await requestApi(`/documents/${id}/analysis`, {
    ...json('POST', { ...input, consent_destination: destination, consent_model_revision: revision }), signal,
  })
  if (!response.ok) {
    const payload = await response.json().catch(() => null)
    throw new ApiError(payload?.error?.message || '无法开始生成。', payload?.error?.code || 'analysis_error')
  }
  if (!response.body || !response.headers.get('Content-Type')?.includes('text/event-stream')) {
    throw new ApiError('未收到有效的分析响应。', 'invalid_stream')
  }
  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  try {
    while (true) {
      const { value, done } = await reader.read()
      if (done) throw new ApiError('连接在回答完成前中断。', 'incomplete_stream')
      buffer += decoder.decode(value, { stream: true })
      let boundary: number
      while ((boundary = buffer.indexOf('\n\n')) !== -1) {
        const packet = buffer.slice(0, boundary)
        buffer = buffer.slice(boundary + 2)
        const kind = packet.match(/^event: ([a-z]+)$/m)?.[1]
        const data = packet.match(/^data: (.+)$/m)?.[1]
        if (!kind || !data) continue
        const event = { kind, ...JSON.parse(data) } as AnalysisEvent
        if (event.kind === 'error') throw new ApiError(event.message, 'model_error')
        onEvent(event)
        if (event.kind === 'done') return
      }
      if (buffer.length > 64 * 1024) throw new ApiError('分析响应格式无效。', 'invalid_stream')
    }
  } finally {
    await reader.cancel().catch(() => {})
    reader.releaseLock()
  }
}

export interface Conversation {
  id: string
  title: string
  updated_at: string
}

export interface SavedAnswer {
  id: string
  conversation_id: string
  question: string
  mode: AnalysisInput['mode']
  page: number | null
  parts: Array<string | Evidence>
  selected_text: string | null
  sent_chunks: number
  total_chunks: number
  created_at: string
}

export interface NoteSource {
  id: string
  document_id: string
  page: number
  text: string
  chapter: string | null
  rects: { x: number, y: number, width: number, height: number }[]
}

export interface NoteSummary {
  id: string
  title: string
  document_id: string | null
  answer_id: string | null
  updated_at: string
  favorite: boolean
  tags: string[]
  origin: 'personal' | 'excerpt' | 'assistant' | 'research'
  excerpt: string
}

export interface NoteRecord extends Omit<NoteSummary, 'excerpt'> {
  body: string
  sources: NoteSource[]
}

export interface WorkspaceSettings {
  png: boolean
  ocr_languages: string[]
  ocr_language: string | null
  ocr_max_pages: number
  storage: 'local'
  version: string
  model: string | null
  destination: string | null
  model_base_url: string | null
  model_source: 'workspace' | 'deployment' | null
  model_key_saved: boolean
}

export interface WorkspaceStorage {
  documents: number
  original_bytes: number
  artifacts: number
  artifact_bytes: number
  indexed_documents: number
  index_chunks: number
}

export const ocrNames: Record<string, string> = { eng: '英语', chi_sim: '简体中文', 'chi_sim+eng': '中英文混合' }
