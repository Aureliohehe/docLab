import type { DocumentRecord, ProcessingTask, TaskStatus } from './api'

export const taskStatusNames: Record<TaskStatus, string> = {
  queued: '排队中', running: '处理中', succeeded: '已完成', failed: '失败', cancelled: '已取消',
}

export function taskActive(task: Pick<ProcessingTask, 'status'>) {
  return task.status === 'queued' || task.status === 'running'
}

export function taskSources(task: ProcessingTask, documents: DocumentRecord[]) {
  const ids = task.source_ids ?? (task.document_id ? [task.document_id] : [])
  return ids.map((id) => {
    const current = documents.find((doc) => doc.id === id)
    const snapshot = task.source_documents?.find((doc) => doc.id === id)
    return { id, document: current ?? snapshot, available: Boolean(current) }
  })
}

export function taskDetailLink(id: string) {
  return { name: 'tasks', query: { selected: id } }
}

export function taskResultLink(task: ProcessingTask, documents: DocumentRecord[]) {
  if (task.operation === 'research') return task.result?.research_id ?
    { name: 'research', params: { id: task.result.research_id } } : undefined
  if (task.status !== 'succeeded' || task.operation === 'ocr' || task.operation === 'index') return
  return { name: 'tools', query: { op: task.operation, task: task.id,
    document: taskSources(task, documents).filter(({ available }) => available).map(({ id }) => id) } }
}

export function taskProgressText(task: ProcessingTask) {
  if (task.status === 'queued') return '已加入处理队列'
  if (task.operation === 'research') return task.result?.research_current ?? '正在调研'
  const progress = task.progress
  if (!progress) return '正在处理'
  if (progress.completed === progress.total) return '页面检查完成，正在写入结果'
  return '已处理 ' + progress.completed + ' / ' + progress.total + ' 页'
}
