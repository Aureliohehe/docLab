<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { api, json, message, ocrNames, sizeLabel } from '../api'
import type { WorkspaceSettings } from '../api'
import { useWorkspace } from '../store'
import { dark } from '../theme'

const store = useWorkspace()
const route = useRoute()
const modelSection = ref<HTMLElement>()
const current = ref<WorkspaceSettings>()
const language = ref('')
const busy = ref(false)
const error = ref('')
const notice = ref('')
const testing = ref(false)
const modelError = ref('')
const modelNotice = ref('')

watch([modelSection, () => route.hash], ([section, hash]) => {
  if (hash === '#model-service') {
    section?.scrollIntoView({ block: 'start' })
    section?.focus({ preventScroll: true })
  }
}, { flush: 'post' })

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

async function testModel() {
  if (testing.value || !current.value?.destination) return
  testing.value = true
  modelNotice.value = ''
  modelError.value = ''
  try {
    await api('/settings/model-test', json('POST', { destination: current.value.destination }))
    modelNotice.value = '连接成功，模型已返回完整响应。'
  } catch (cause) { modelError.value = message(cause) }
  finally { testing.value = false }
}

onMounted(load)
</script>

<template>
  <div class="page">
    <div class="page-head"><div><h1>设置</h1></div></div>
    <p v-if="error" class="error" role="alert">{{ error }} <button v-if="!current" class="button" @click="load">重试</button></p>
    <p v-if="!current && busy" class="loading" role="status">正在读取设置…</p>
    <div v-if="current" class="settings-grid">
      <section class="setting-row">
        <h2>外观</h2>
        <div class="setting-content"><label class="field">主题<select v-model="dark" aria-label="主题"><option :value="false">浅色</option><option :value="true">深色</option></select></label></div>
      </section>
      <section class="setting-row"><h2>OCR</h2>
        <div class="setting-content">
        <form v-if="current.ocr_languages.length" class="setting-card-form" @submit.prevent="saveLanguage">
          <label class="field">识别语言<select v-model="language" aria-label="识别语言"><option v-for="item in current.ocr_languages" :key="item" :value="item">{{ ocrNames[item] }}</option></select></label>
          <button class="button" :disabled="busy">保存识别语言</button>
          <p v-if="notice" role="status">{{ notice }}</p>
        </form>
        <p v-else class="muted">服务器需安装 Poppler、Tesseract 及语言包。</p>
        <p class="muted">每次最多识别 {{ current.ocr_max_pages }} 页。</p>
        </div>
      </section>
      <section id="model-service" ref="modelSection" class="setting-row" tabindex="-1" aria-label="模型服务"><h2>模型服务</h2>
        <div class="setting-content">
          <template v-if="current.model && current.destination">
            <dl class="setting-values"><div><dt>模型</dt><dd>{{ current.model }}</dd></div><div><dt>发送目标</dt><dd>{{ current.destination }}</dd></div></dl>
            <p class="muted">连接测试向该服务发送固定的测试短句。</p>
            <button class="button" type="button" :disabled="testing" @click="testModel">{{ testing ? '正在测试连接…' : '测试连接' }}</button>
            <p v-if="modelNotice" role="status">{{ modelNotice }}</p>
            <p v-if="modelError" class="error" role="alert">{{ modelError }}</p>
          </template>
          <p v-else class="muted">尚未配置。管理员可在服务器环境中设置模型服务。</p>
        </div>
      </section>
      <section class="setting-row"><h2>文档隐私</h2>
        <div class="setting-content"><p>查找原文使用本地索引。发送原文片段前，请在文档助手中核对目标地址和检索范围。</p></div>
      </section>
      <section class="setting-row"><h2>本地存储</h2>
        <div class="setting-content">
          <p>{{ store.documents.length }} 份 PDF，原件占用 {{ store.documents.length ? sizeLabel(store.documents.reduce((sum, document) => sum + document.size, 0)) : '0 KB' }}</p>
          <p class="muted">原件、产物及 SQLite 数据保存在服务器的数据目录。管理员通过部署命令执行备份和恢复。</p>
        </div>
      </section>
    </div>
  </div>
</template>
