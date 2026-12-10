<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, provide, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Activity, ArrowUpFromLine, FolderOpen, House, Moon, NotebookPen, PanelLeftClose, PanelLeftOpen, Search, Settings, Sun, Wrench } from 'lucide-vue-next'
import { darkTheme, NConfigProvider, NMessageProvider, zhCN } from 'naive-ui'
import { useWorkspace } from './store'
import { message } from './api'
import BrandLogo from './components/BrandLogo.vue'
import UploadDialog from './components/UploadDialog.vue'
import TaskBell from './components/TaskBell.vue'
import TaskAlerts from './components/TaskAlerts.vue'
import { useTaskPolling } from './taskPolling'
import { taskActive } from './tasks'
import { dark, toggleTheme } from './theme'
import { browserPreference } from './browserPreferences'
import { operations } from './tools'
import './taskCenter.css'

const router = useRouter()
const route = useRoute()
const store = useWorkspace()
const ready = ref(false)
const error = ref('')
const uploading = ref(false)
const uploadDialog = ref<InstanceType<typeof UploadDialog>>()
const mainContent = ref<HTMLElement>()
const navigation = browserPreference('doclab-navigation', ['full', 'compact'], 'full')
const isReader = computed(() => route.name === 'reader')
const layout = computed(() => {
  if (route.name === 'settings') return 'focused'
  if (isReader.value || route.name === 'library' || route.name === 'notes' ||
      route.name === 'tools' && operations.some((operation) => operation === route.query.op)) return 'workspace'
  return 'standard'
})
const themeOverrides = computed(() => ({
  common: {
    primaryColor: dark.value ? '#8bd8b7' : '#166c55',
    primaryColorHover: dark.value ? '#b1e8cf' : '#125743',
    primaryColorPressed: dark.value ? '#70bd9d' : '#104a3a',
    primaryColorSuppl: dark.value ? '#a2e3c4' : '#166c55',
    borderRadius: '7px',
    cubicBezierEaseInOut: 'var(--motion-ease-in-out)',
    cubicBezierEaseOut: 'var(--motion-ease-out)',
  },
}))
const nav = [
  { name: 'home', path: '/', label: '首页', icon: House },
  { name: 'library', path: '/library', label: '资料库', icon: FolderOpen },
  { name: 'notes', path: '/notes', label: '笔记', icon: NotebookPen },
  { name: 'tools', path: '/tools', label: '工具', icon: Wrench },
  { name: 'tasks', path: '/tasks', label: '活动', icon: Activity },
  { name: 'settings', path: '/settings', label: '偏好设置', icon: Settings },
]
const current = computed(() => nav.find((item) => item.name === route.name)?.label)
useTaskPolling(() => ready.value && !document.hidden, undefined,
  () => route.name === 'tasks' || store.tasks.some(taskActive) ? 1200 : 4000)

function search() {
  void router.push({ name: 'library', query: { focus: 'search' } }).then(() => {
    document.querySelector<HTMLInputElement>('#library-search')?.focus()
  })
}

function shortcut(event: KeyboardEvent) {
  if (!event.defaultPrevented && (event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k' && !uploading.value && !isReader.value && !document.querySelector('[role="dialog"][aria-modal="true"]')) {
    event.preventDefault()
    search()
  }
}

async function start() {
  error.value = ''
  try {
    await store.initialize()
    ready.value = true
  } catch (cause) {
    error.value = message(cause)
  }
}

provide('open-upload', async (file?: File) => {
  uploading.value = true
  if (file) {
    await nextTick()
    await uploadDialog.value?.submit(file)
  }
})
onMounted(() => {
  void start()
  window.addEventListener('keydown', shortcut)
})
onUnmounted(() => window.removeEventListener('keydown', shortcut))
</script>

<template>
  <NConfigProvider :theme="dark ? darkTheme : null" :locale="zhCN" :theme-overrides="themeOverrides">
    <NMessageProvider>
      <TaskAlerts v-if="ready" />
      <a href="#main-content" class="skip-link" @click.prevent="mainContent?.focus()">跳到主要内容</a>
      <div class="shell" :class="{ 'reading-shell': isReader, 'is-workspace': ready && layout === 'workspace', 'nav-compact': isReader || navigation === 'compact' }">
        <aside class="workspace-sidebar">
          <RouterLink class="brand" to="/" aria-label="Noema 首页" title="Noema 首页"><BrandLogo /></RouterLink>
          <nav aria-label="主导航">
            <RouterLink v-for="item in nav" :key="item.name" :to="item.path" :aria-label="item.label" :title="item.label"
              :class="{ 'nav-preferences': item.name === 'settings', 'nav-current': route.name === item.name || item.name === 'library' && isReader }"
              :aria-current="route.name === item.name ? 'page' : undefined">
              <component :is="item.icon" :size="16" /> <span>{{ item.label }}</span>
            </RouterLink>
          </nav>
          <div class="sidebar-bottom">
            <button v-if="!isReader" class="theme-button nav-toggle" type="button"
              :aria-label="navigation === 'full' ? '收起主导航' : '展开主导航'"
              :title="navigation === 'full' ? '收起主导航' : '展开主导航'"
              :aria-expanded="navigation === 'full'" @click="navigation = navigation === 'full' ? 'compact' : 'full'">
              <component :is="navigation === 'full' ? PanelLeftClose : PanelLeftOpen" :size="17" />
              <span>收起主导航</span>
            </button>
            <button class="theme-button" type="button" :aria-label="dark ? '切换浅色' : '切换深色'" :title="dark ? '切换浅色' : '切换深色'" @click="toggleTheme">
              <component :is="dark ? Sun : Moon" :size="17" /> <span>{{ dark ? '切换浅色' : '切换深色' }}</span>
            </button>
          </div>
        </aside>
        <div class="main-shell">
          <header v-if="!isReader" class="topbar">
            <div class="topbar-inner">
              <span class="mobile-location">{{ current }}</span>
              <div class="top-actions">
                <button class="search-trigger" aria-label="搜索文档 ⌘ / Ctrl K" aria-keyshortcuts="Control+K Meta+K" @click="search"><Search :size="16" /><span>搜索文档</span><kbd>⌘ / Ctrl K</kbd></button>
                <div class="topbar-utilities">
                  <TaskBell v-if="ready" />
                  <button class="button primary" :disabled="!ready" @click="uploading = true"><ArrowUpFromLine :size="16" /> 上传 PDF</button>
                </div>
              </div>
            </div>
          </header>
          <main id="main-content" ref="mainContent" tabindex="-1" :class="['main-content', 'layout-' + layout, { 'reader-content': ready && isReader,
              'notes-content': ready && route.name === 'notes', 'library-content-shell': ready && route.name === 'library' }]">
            <RouterView v-if="ready" v-slot="{ Component }">
              <Transition name="workspace-route">
                <component :is="Component" :key="route.path" />
              </Transition>
            </RouterView>
            <div v-else-if="error" class="empty card">
              <h1>无法打开 Noema</h1><p role="alert">{{ error }}</p><button class="button" @click="start">重试</button>
            </div>
            <p v-else class="loading" role="status">正在打开 Noema…</p>
          </main>
        </div>
      </div>
      <UploadDialog ref="uploadDialog" v-model:open="uploading" />
    </NMessageProvider>
  </NConfigProvider>
</template>
