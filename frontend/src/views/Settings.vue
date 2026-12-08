<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { Database, Languages, Moon, Sparkles } from 'lucide-vue-next'
import { api, json, message, ocrNames, sizeLabel } from '../api'
import type { WorkspaceSettings } from '../api'
import { useWorkspace } from '../store'
import { dark } from '../theme'

const store = useWorkspace()
const current = ref<WorkspaceSettings>()
const language = ref('')
const busy = ref(false)
const error = ref('')
const notice = ref('')

async function load() {
  error.value = ''
  busy.value = true
  try {
    current.value = await api<WorkspaceSettings>('/settings')
    language.value = current.value.ocr_language || ''
  } catch (cause) { error.value = message(cause) }
  finally { busy.value = false }
}

async function saveLanguage() {
  busy.value = true
  notice.value = ''
  error.value = ''
  try {
    current.value = await api<WorkspaceSettings>('/settings', json('PATCH', { ocr_language: language.value }))
    notice.value = 'OCR 语言偏好已保存。'
  } catch (cause) { error.value = message(cause) }
  finally { busy.value = false }
}

onMounted(load)
</script>

<template>
  <div class="page">
    <div class="page-head"><div><h1>设置</h1><p>管理阅读外观和工作区处理选项。</p></div></div>
    <p v-if="error" class="error" role="alert">{{ error }} <button v-if="!current" class="button" @click="load">重试</button></p>
    <p v-if="!current && busy" class="loading" role="status">正在读取设置…</p>
    <div v-if="current" class="settings-grid">
      <section class="card setting-card"><h2><Moon :size="17" /> 外观</h2><label class="field">主题<select v-model="dark" aria-label="主题"><option :value="false">浅色</option><option :value="true">深色</option></select></label></section>
      <section class="card setting-card"><h2><Languages :size="17" /> OCR</h2>
        <form v-if="current.ocr_languages.length" class="setting-card-form" @submit.prevent="saveLanguage">
          <label class="field">识别语言<select v-model="language" aria-label="识别语言"><option v-for="item in current.ocr_languages" :key="item" :value="item">{{ ocrNames[item] }}</option></select></label>
          <button class="button" :disabled="busy">保存识别语言</button>
          <p v-if="notice" role="status">{{ notice }}</p>
        </form>
        <p v-else class="muted">服务器需安装 Poppler、Tesseract 及语言包。</p>
        <p class="muted">每次最多识别 {{ current.ocr_max_pages }} 页。</p>
      </section>
      <section class="card setting-card"><h2><Sparkles :size="17" /> 模型服务</h2>
        <p v-if="current.model">{{ current.model }} · {{ current.destination }}</p><p v-else class="muted">尚未配置。可在后端环境中设置模型服务。</p>
      </section>
      <section class="card setting-card"><h2><Database :size="17" /> 本地存储</h2>
        <p>{{ store.documents.length }} 份 PDF，原件占用 {{ store.documents.length ? sizeLabel(store.documents.reduce((sum, document) => sum + document.size, 0)) : '0 KB' }}</p>
        <p class="muted">原件、产物及 SQLite 数据保存在服务器的数据目录。</p>
      </section>
    </div>
  </div>
</template>
