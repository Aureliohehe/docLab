<script setup lang="ts">
import { h, watch } from 'vue'
import { RouterLink, useRouter } from 'vue-router'
import { useMessage } from 'naive-ui'
import { artifactUrl, message } from '../api'
import { useWorkspace } from '../store'
import { taskDetailLink, taskResultLink, taskSources } from '../tasks'
import { taskTool } from '../tools'

const store = useWorkspace()
const router = useRouter()
const notify = useMessage()
const statuses = new Map(store.tasks.map((task) => [task.id, task.status]))
const opened = Date.now()
const retrying = new Set<string>()

async function retry(id: string) {
  if (retrying.has(id)) return
  retrying.add(id)
  try {
    const task = await store.actOnTask(id, 'retry')
    await router.push(taskDetailLink(task.id))
  } catch (cause) {
    notify.error(message(cause))
  } finally { retrying.delete(id) }
}

watch(() => store.tasks.slice(), (tasks) => {
  for (const task of tasks) {
    const previous = statuses.get(task.id)
    statuses.set(task.id, task.status)
    if (task.status !== 'succeeded' && task.status !== 'failed') continue
    if (!(previous === 'queued' || previous === 'running' ||
      !previous && task.finished_at && Date.parse(task.finished_at) >= opened)) continue

    const succeeded = task.status === 'succeeded'
    const result = taskResultLink(task, store.documents)
    const completed = task.operation === 'research' ? '已整理 ' + (task.result?.papers ?? 0) + ' 篇论文'
      : task.artifacts.length ? '已生成 ' + task.artifacts.length + ' 个文件' : '索引结果已更新'
    const describe = succeeded ? completed : task.error || '请查看任务详情后重试'
    const first = task.artifacts[0]
    const sources = taskSources(task, store.documents)
    const canRetry = !succeeded && sources.length > 0 && sources.every(({ available }) => available)
    const links = [
      h(RouterLink, { to: taskDetailLink(task.id), class: 'text-link' }, () => succeeded ? '查看详情' : '查看原因'),
      canRetry ? h('button', { type: 'button', class: 'text-link', onClick: () => retry(task.id) }, '重试') : null,
      succeeded && result ? h(RouterLink, { to: result, class: 'text-link' }, () => '查看结果') : null,
      succeeded && !result && task.document_id && store.documents.some(({ id }) => id === task.document_id)
        ? h(RouterLink, { to: { name: 'reader', params: { id: task.document_id }, query: { assistant: 'question' } }, class: 'text-link' }, () => '打开研究助手') : null,
      succeeded && first && task.artifacts.length === 1 ? h('a', { href: artifactUrl(first.id), download: '', class: 'text-link' }, '下载文件') : null,
    ]
    const render = () => h('div', { class: 'task-toast' }, [
      h('strong', taskTool(task.operation).name + (succeeded ? '完成' : '失败')),
      h('p', describe),
      h('div', { class: 'task-toast-actions' }, links),
    ])
    if (succeeded) notify.success(render, { duration: 6500, closable: true, keepAliveOnHover: true })
    else notify.error(render, { duration: 8000, closable: true, keepAliveOnHover: true })
  }
  const stored = new Set(tasks.map(({ id }) => id))
  for (const id of statuses.keys()) {
    if (!stored.has(id)) statuses.delete(id)
  }
})
</script>

<template></template>
