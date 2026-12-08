<script setup lang="ts">
import { computed, inject } from 'vue'
import { ArrowDownToLine, ArrowRight, ArrowUpFromLine, FileText, FolderOpen, HardDrive, Layers3, LibraryBig } from 'lucide-vue-next'
import { dateLabel, fileUrl, sizeLabel } from '../api'
import { useWorkspace } from '../store'
import { pageOperations, taskTool, tools } from '../tools'
import TaskStatus from '../components/TaskStatus.vue'

const store = useWorkspace()
const upload = inject<() => void>('open-upload')!
const latest = computed(() => store.documents.slice(0, 5))
const totalSize = computed(() => store.documents.reduce((sum, doc) => sum + doc.size, 0))
</script>

<template>
  <div class="page dashboard">
    <div class="page-head"><div><h1>文档工作台</h1><p>集中管理、阅读和处理你的 PDF。</p></div></div>
    <section class="intro">
      <div class="hero">
        <div class="hero-drawing" aria-hidden="true"><i></i><i></i><i><span></span><span></span><span></span></i></div>
        <div class="hero-body">
          <span class="hero-label"><Layers3 :size="16" /> 文档导入</span>
          <h2>从一份 PDF 开始</h2>
          <p>上传后即可在线阅读、整理文档或处理页面。</p>
          <button class="button hero-button" @click="upload"><ArrowUpFromLine :size="17" /> 上传 PDF</button>
        </div>
      </div>
      <div class="card overview">
        <h2>工作区概览</h2>
        <div><span class="metric-icon mint"><LibraryBig :size="18" /></span><p>文档<strong>{{ store.documents.length }}</strong></p></div>
        <div><span class="metric-icon sky"><HardDrive :size="18" /></span><p>原件占用<strong>{{ totalSize ? sizeLabel(totalSize) : '0 KB' }}</strong></p></div>
      </div>
    </section>
    <section class="dash-section">
      <div class="section-head"><h2>快捷工具</h2><RouterLink class="text-link" to="/tools">全部工具 <ArrowRight :size="15" /></RouterLink></div>
      <div class="tool-grid">
        <RouterLink v-for="op in pageOperations" :key="op" class="tool-card card" :to="{ name: 'tools', query: { op } }">
          <span :class="['tool-icon', tools[op].color]"><component :is="tools[op].icon" :size="22" /></span>
          <ArrowRight :size="16" class="tool-arrow" />
          <strong>{{ tools[op].name }}</strong><small>{{ tools[op].description }}</small>
        </RouterLink>
      </div>
    </section>
    <section class="dash-section">
      <div class="section-head"><h2>最近文档</h2><RouterLink class="text-link" to="/library">查看文档库 <ArrowRight :size="15" /></RouterLink></div>
      <div v-if="!latest.length" class="empty card"><span class="empty-icon"><FolderOpen :size="25" /></span><strong>文档库还是空的</strong><p>上传第一份 PDF，开始阅读或处理页面。</p></div>
      <div v-else class="card recent-list">
        <div v-for="doc in latest" :key="doc.id" class="recent-row">
          <span class="file-icon"><FileText :size="19" /></span>
          <RouterLink :to="{ name: 'reader', params: { id: doc.id } }" class="doc-name">{{ doc.name }}</RouterLink>
          <span class="muted">{{ dateLabel(doc.created_at) }}</span>
          <a download :href="fileUrl(doc.id, true)" class="icon-btn" :aria-label="'下载 ' + doc.name"><ArrowDownToLine :size="17" /></a>
        </div>
      </div>
    </section>
    <section v-if="store.tasks.length" class="dash-section">
      <div class="section-head"><h2>最近任务</h2><RouterLink class="text-link" to="/tasks">查看记录 <ArrowRight :size="15" /></RouterLink></div>
      <div class="card recent-list">
        <div v-for="task in store.tasks.slice(0, 3)" :key="task.id" class="recent-row">
          <span :class="['metric-icon', taskTool(task.operation).color]"><component :is="taskTool(task.operation).icon" :size="17" /></span>
          <RouterLink :to="{ name: 'tasks', query: { selected: task.id } }" class="doc-name">{{ taskTool(task.operation).name }}</RouterLink>
          <TaskStatus :status="task.status" />
          <span class="muted">{{ dateLabel(task.created_at) }}</span>
        </div>
      </div>
    </section>
  </div>
</template>
