<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, provide, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { ArrowLeft, ArrowUpFromLine, FileText, Moon, PanelLeftClose, PanelLeftOpen, Search, Sun } from 'lucide-vue-next'
import { darkTheme, NConfigProvider, NMessageProvider, zhCN } from 'naive-ui'
import { useWorkspace } from './store'
import { message } from './api'
import { workspaceNavigation as nav } from './workspaceNavigation'
import CommandPalette from './components/CommandPalette.vue'
import BrandLogo from './components/BrandLogo.vue'
import UploadDialog from './components/UploadDialog.vue'
import TaskBell from './components/TaskBell.vue'
import TaskAlerts from './components/TaskAlerts.vue'
import { useTaskPolling } from './taskPolling'
import { taskActive } from './tasks'
import { dark, toggleTheme } from './theme'
import { browserPreference } from './browserPreferences'
import { operations } from './tools'
import { readingPosition } from './reading'
import { researchReturn } from './research'
import './taskCenter.css'
import './appShell.css'

const route = useRoute()
const store = useWorkspace()
const ready = ref(false)
const error = ref('')
const uploading = ref(false)
const commandsOpen = ref(false)
const uploadDialog = ref<InstanceType<typeof UploadDialog>>()
const mainContent = ref<HTMLElement>()
const navigation = browserPreference('doclab-navigation', ['full', 'compact'], 'full')
const searchShortcut = /Mac|iPhone|iPad/.test(navigator.platform) ? '⌘ K' : 'Ctrl K'
const isReader = computed(() => route.name === 'reader')
const currentPage = computed(() => isReader.value ? 'library' : route.name === 'research-project' ? 'research' : route.name)
const recentDocuments = computed(() => {
  if (isReader.value || navigation.value === 'compact') return []
  return store.documents.map((doc) => ({ doc, ...readingPosition(doc.id) }))
    .filter(({ doc, opened, page }) => opened || page && page <= doc.pages)
    .sort((a, b) => b.opened - a.opened)
    .slice(0, 3)
})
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
const current = computed(() => nav.find((item) => item.name === currentPage.value)?.label)
const returnToResearch = computed(() => route.name === 'library' || route.name === 'notes'
  ? researchReturn(route.query.research, route.query.researchProject) : undefined)
const scrollPositions = new Map<string, number>()
const scrollKey = computed(() => layout.value === 'workspace' ? undefined : route.path)
watch(scrollKey, async (key, previous) => {
  if (previous && mainContent.value) scrollPositions.set(previous, mainContent.value.scrollTop)
  await nextTick()
  if (key === scrollKey.value && !route.hash) mainContent.value?.scrollTo({ top: key ? scrollPositions.get(key) ?? 0 : 0 })
})
useTaskPolling(() => ready.value && !document.hidden, undefined,
  () => route.name === 'tasks' || store.tasks.some(taskActive) ? 1200 : 4000)

function shortcut(event: KeyboardEvent) {
  if (event.defaultPrevented || event.isComposing || event.repeat || event.altKey || event.shiftKey || !ready.value || !(event.ctrlKey || event.metaKey) || event.key.toLowerCase() !== 'k') return
  if (!commandsOpen.value && (uploading.value || document.querySelector('[role="dialog"][aria-modal="true"], dialog[open]'))) return
  event.preventDefault()
  commandsOpen.value = !commandsOpen.value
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

provide('open-commands', () => { commandsOpen.value = true })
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
      <div class="shell" :class="{ 'reading-shell': isReader, 'nav-compact': isReader || navigation === 'compact', 'home-shell': route.name === 'home' }">
        <aside class="workspace-sidebar">
          <RouterLink class="brand" to="/" aria-label="Noema 首页" title="Noema 首页"><BrandLogo /></RouterLink>
          <nav aria-label="主导航">
            <template v-for="item in nav" :key="item.name">
              <div v-if="item.name === 'settings' && recentDocuments.length" class="sidebar-recent">
                <p id="sidebar-recent-title">最近阅读</p>
                <ul aria-labelledby="sidebar-recent-title">
                  <li v-for="{ doc } in recentDocuments" :key="doc.id">
                    <RouterLink :to="{ name: 'reader', params: { id: doc.id } }" :aria-label="`打开最近阅读：${doc.name}`" :title="doc.name">
                      <FileText :size="14" aria-hidden="true" /> <span translate="no">{{ doc.name }}</span>
                    </RouterLink>
                  </li>
                </ul>
              </div>
              <RouterLink :to="item.path" :aria-label="item.label" :title="item.label"
                :class="{ 'nav-preferences': item.name === 'settings', 'nav-tools': item.name === 'tools', 'nav-current': currentPage === item.name }"
                :aria-current="currentPage === item.name ? (isReader ? 'location' : 'page') : undefined">
                <component :is="item.icon" :size="16" aria-hidden="true" />
                <span :class="{ 'nav-label-wide': item.name === 'settings' }">{{ item.label }}</span>
                <span v-if="item.name === 'settings'" class="nav-label-short" aria-hidden="true">设置</span>
              </RouterLink>
            </template>
          </nav>
          <div class="sidebar-bottom">
            <button v-if="!isReader" class="theme-button nav-toggle" type="button"
              :aria-label="navigation === 'full' ? '收起主导航' : '展开主导航'"
              :title="navigation === 'full' ? '收起主导航' : '展开主导航'"
              :aria-expanded="navigation === 'full'" @click="navigation = navigation === 'full' ? 'compact' : 'full'">
              <component :is="navigation === 'full' ? PanelLeftClose : PanelLeftOpen" :size="17" />
              <span>{{ navigation === 'full' ? '收起主导航' : '展开主导航' }}</span>
            </button>
            <button class="theme-button" type="button" :aria-label="dark ? '切换浅色' : '切换深色'" :title="dark ? '切换浅色' : '切换深色'" @click="toggleTheme">
              <component :is="dark ? Sun : Moon" :size="17" /> <span>{{ dark ? '切换浅色' : '切换深色' }}</span>
            </button>
          </div>
        </aside>
        <div class="main-shell">
          <header v-if="!isReader" class="topbar">
            <div class="topbar-inner">
              <div class="topbar-location">
                <RouterLink v-if="returnToResearch" class="icon-btn" :to="returnToResearch" title="返回调研" aria-label="返回调研"><ArrowLeft :size="16" aria-hidden="true" /></RouterLink>
                <h1 v-if="route.name === 'library'" class="workspace-location">{{ current }}</h1>
                <span v-else class="workspace-location">{{ current }}</span>
              </div>
              <div class="topbar-utilities">
                <button type="button" class="search-trigger" :disabled="!ready" aria-keyshortcuts="Control+K Meta+K"
                  :title="`搜索或执行命令（${searchShortcut}）`" @click="commandsOpen = true">
                  <Search :size="16" aria-hidden="true" /><span>搜索或执行命令</span><kbd aria-hidden="true">{{ searchShortcut }}</kbd>
                </button>
                <TaskBell v-if="ready" />
                <button type="button" class="button shell-upload" :disabled="!ready" title="上传 PDF" @click="uploading = true"><ArrowUpFromLine :size="16" /> 上传 PDF</button>
              </div>
            </div>
          </header>
          <main id="main-content" ref="mainContent" tabindex="-1" :class="['main-content', 'layout-' + layout, { 'reader-content': ready && isReader,
              'notes-content': ready && route.name === 'notes', 'library-content-shell': ready && route.name === 'library' }]">
            <RouterView v-if="ready" v-slot="{ Component }">
              <component :is="Component" :key="route.path" />
            </RouterView>
            <div v-else-if="error" class="empty card">
              <h1>无法打开 Noema</h1><p role="alert">{{ error }}</p><button class="button" @click="start">重试</button>
            </div>
            <p v-else class="loading" role="status">正在打开 Noema…</p>
          </main>
        </div>
      </div>
      <CommandPalette v-if="ready" v-model:open="commandsOpen" />
      <UploadDialog ref="uploadDialog" v-model:open="uploading" />
    </NMessageProvider>
  </NConfigProvider>
</template>
