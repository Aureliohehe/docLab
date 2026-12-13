<script setup lang="ts">
import BrandLogo from '../components/BrandLogo.vue'
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { ArrowUpRight, ChevronRight } from 'lucide-vue-next'
import { api, json, message, ocrNames, sizeLabel } from '../api'
import type { WorkspaceSettings, WorkspaceStorage } from '../api'
import { density, preferenceSaveError, readerZoom, resumeReading } from '../browserPreferences'
import { useWorkspace } from '../store'
import { theme } from '../theme'
import '../settings.css'

const project = 'https://github.com/Aureliohehe/docLab'
const guide = project + '#研究助手与模型配置'
const themes = [
  { id: 'light', label: '浅色' },
  { id: 'dark', label: '深色' },
  { id: 'system', label: '跟随系统' },
] as const
const route = useRoute()
const store = useWorkspace()
const readerReturn = computed(() => {
  if (route.hash !== '#model-service') return
  const document = store.documents.find((item) => item.id === route.query.document)
  const page = typeof route.query.page === 'string' && /^[1-9]\d*$/.test(route.query.page) ? Number(route.query.page) : 0
  if (!document || page > document.pages || page < 1) return
  return {
    name: 'reader',
    params: { id: document.id },
    query: { page, assistant: route.query.assistant === 'summary' ? 'summary' : 'question' },
  }
})
const modelSection = ref<HTMLElement>()
const current = ref<WorkspaceSettings>()
const storage = ref<WorkspaceStorage>()
const loading = ref(false)
const storageLoading = ref(false)
const settingsError = ref('')
const storageError = ref('')
const browserNotice = ref('')
const language = ref('')
const languageSaving = ref(false)
const languageError = ref('')
const languageNotice = ref('')
const modelNotice = ref('')
const modelState = ref<'untested' | 'testing' | 'connected' | 'failed'>('untested')
const deepSeekBase = 'https://api.deepseek.com'
const deepSeekModel = 'deepseek-flash'
const modelProvider = ref<'deepseek' | 'custom'>('deepseek')
const modelBase = ref('')
const modelId = ref('')
const modelKey = ref('')
const removeKey = ref(false)
const receipt = ref('')
const savingModel = ref(false)
const modelSaveError = ref('')
const confirmClear = ref(false)
const editingModel = ref(false)
const modelDisabled = ref(false)
const baseField = ref<HTMLInputElement>()
const keyField = ref<HTMLInputElement>()
const editModelTrigger = ref<HTMLButtonElement>()
let storageRequest = 0

const configured = computed(() => Boolean(current.value?.model && current.value.destination))
const modelBusy = computed(() => modelState.value === 'testing' || savingModel.value || languageSaving.value)
const draftBase = computed(() => modelProvider.value === 'deepseek' ? deepSeekBase : modelBase.value.trim().replace(/\/+$/, ''))
const draftModel = computed(() => modelProvider.value === 'deepseek' ? deepSeekModel : modelId.value.trim())
const canTestModel = computed(() => Boolean(draftBase.value && draftModel.value &&
  (modelProvider.value === 'custom' || modelKey.value.trim() || canKeepKey.value && !removeKey.value)))
const draftChanged = computed(() => draftBase.value !== (current.value?.model_base_url ?? '') ||
  draftModel.value !== (current.value?.model ?? '') || Boolean(modelKey.value.trim()) || removeKey.value)
const canKeepKey = computed(() => current.value?.model_key_saved && draftBase.value === current.value.model_base_url)
const serviceLabel = computed(() => {
  if (receipt.value) return '已测试 · 待保存'
  if (modelState.value === 'testing') return '正在测试'
  if (modelState.value === 'failed') return '连接失败'
  if (!configured.value) return modelDisabled.value ? '已停用' : '未配置'
  return modelState.value === 'connected' ? '已连接' : '已配置 · 待测试'
})

watch([modelSection, () => route.hash], ([section, hash]) => {
  if (!section || hash !== '#model-service') return
  requestAnimationFrame(() => {
    if (!section.isConnected || route.hash !== hash) return
    section.scrollIntoView({ block: 'start' })
    section.focus({ preventScroll: true })
  })
}, { flush: 'post' })

watch([theme, density, resumeReading, readerZoom], () => {
  browserNotice.value = preferenceSaveError.value ? '' : '偏好已保存到当前浏览器。'
})
watch(() => store.documents.length, () => { void loadStorage() })
watch(canKeepKey, (keepable) => {
  if (!keepable) removeKey.value = false
}, { flush: 'sync' })
watch(modelProvider, () => {
  modelKey.value = ''
  removeKey.value = false
}, { flush: 'sync' })
watch([modelProvider, modelBase, modelId, modelKey, removeKey], () => {
  receipt.value = ''
  modelState.value = 'untested'
  modelNotice.value = ''
  modelSaveError.value = ''
}, { flush: 'sync' })

function updateModel(settings: WorkspaceSettings) {
  current.value = settings
  confirmClear.value = false
  modelProvider.value = !settings.model || (settings.model_base_url === deepSeekBase && settings.model === deepSeekModel)
    ? 'deepseek' : 'custom'
  modelBase.value = settings.model_base_url || ''
  modelId.value = settings.model || ''
  modelKey.value = ''
  removeKey.value = false
  receipt.value = ''
  modelState.value = 'untested'
  modelNotice.value = ''
  modelSaveError.value = ''
  editingModel.value = !settings.model || !settings.destination
}

async function editModel() {
  editingModel.value = true
  await nextTick()
  const field = baseField.value ?? keyField.value
  field?.focus()
}

async function closeModelEditor() {
  if (current.value) updateModel(current.value)
  await nextTick()
  editModelTrigger.value?.focus()
}

async function load() {
  loading.value = true
  settingsError.value = ''
  try {
    const settings = await api<WorkspaceSettings>('/settings')
    updateModel(settings)
    language.value = settings.ocr_language || ''
  } catch (cause) { settingsError.value = message(cause) }
  finally { loading.value = false }
}

async function loadStorage() {
  const request = ++storageRequest
  storageLoading.value = true
  storageError.value = ''
  try {
    const result = await api<WorkspaceStorage>('/settings/storage')
    if (request === storageRequest) storage.value = result
  } catch (cause) {
    if (request === storageRequest) storageError.value = message(cause)
  } finally {
    if (request === storageRequest) storageLoading.value = false
  }
}

async function saveLanguage(event: Event) {
  const choice = (event.target as HTMLSelectElement).value
  if (modelBusy.value || choice === current.value?.ocr_language) return
  language.value = choice
  languageSaving.value = true
  languageNotice.value = ''
  languageError.value = ''
  try {
    const updated = await api<WorkspaceSettings>('/settings', json('PATCH', { ocr_language: choice }))
    current.value = updated
    language.value = updated.ocr_language || ''
    languageNotice.value = '识别语言已保存。'
  } catch (cause) {
    language.value = current.value?.ocr_language || ''
    languageError.value = message(cause)
  } finally { languageSaving.value = false }
}

async function testModel() {
  const destination = current.value?.destination
  if (modelBusy.value || (editingModel.value && !canTestModel.value)) return
  modelState.value = 'testing'
  modelNotice.value = ''
  modelSaveError.value = ''
  receipt.value = ''
  try {
    if (!draftChanged.value && destination) {
      await api('/settings/model-test', json('POST', { destination }))
    } else {
      receipt.value = (await api<{ receipt: string }>('/settings/model/test', json('POST', draftPayload()))).receipt
    }
    modelState.value = 'connected'
    modelNotice.value = receipt.value ? '连接成功，可以保存到当前工作区。' : '连接成功，模型已返回完整响应。'
  } catch (cause) {
    modelState.value = 'failed'
    modelNotice.value = message(cause)
  }
}

function draftPayload() {
  return {
    base_url: draftBase.value,
    model: draftModel.value,
    api_key: modelKey.value.trim() || (removeKey.value ? '' : undefined),
  }
}

async function saveModel() {
  if (modelBusy.value || !receipt.value) return
  savingModel.value = true
  modelSaveError.value = ''
  try {
    updateModel(await api<WorkspaceSettings>('/settings/model', json('PUT', { ...draftPayload(), receipt: receipt.value })))
    modelDisabled.value = false
    modelState.value = 'connected'
    modelNotice.value = '模型配置已保存到当前工作区。'
  } catch (cause) {
    receipt.value = ''
    modelState.value = 'untested'
    modelSaveError.value = message(cause)
  } finally {
    savingModel.value = false
    if (!editingModel.value) {
      await nextTick()
      editModelTrigger.value?.focus()
    }
  }
}

async function clearModel() {
  if (modelBusy.value || !confirmClear.value) return
  savingModel.value = true
  modelSaveError.value = ''
  try {
    updateModel(await api<WorkspaceSettings>('/settings/model', { method: 'DELETE' }))
    modelDisabled.value = true
    modelNotice.value = '已停用当前工作区的模型服务。'
  } catch (cause) { modelSaveError.value = message(cause) }
  finally {
    confirmClear.value = false
    savingModel.value = false
  }
}

function usage(bytes: number) {
  return bytes ? sizeLabel(bytes) : '0 KB'
}

onMounted(() => {
  void load()
  void loadStorage()
})
</script>

<template>
  <div class="page preferences-page">
    <div class="page-head preferences-title">
      <div><h1>偏好设置</h1><p>管理工作区服务和当前浏览器的使用偏好。</p></div>
    </div>

    <div class="preferences-groups">
      <section id="model-service" ref="modelSection" class="card preferences-card" tabindex="-1" aria-labelledby="model-service-title">
        <header class="preferences-header">
          <div><h2 id="model-service-title">AI 模型服务</h2><p>为当前工作区连接 OpenAI 兼容接口，启用问答、摘要、解释和翻译。</p></div>
          <span v-if="current" class="service-badge" :class="['service-' + modelState, { 'service-pending': receipt }]" role="status">{{ serviceLabel }}</span>
        </header>
        <p v-if="loading" class="preferences-message" role="status">正在读取模型服务状态…</p>
        <div v-else-if="settingsError" class="error" role="alert">{{ settingsError }}
          <button class="text-link" type="button" @click="load">重试</button>
        </div>
        <div v-else-if="current" class="workspace-model">
          <div v-if="configured" class="workspace-model-overview">
            <dl class="workspace-model-summary">
              <div><dt>生效模型</dt><dd>{{ current.model }}</dd></div>
              <div><dt>服务来源</dt><dd>{{ current.model_source === 'deployment' ? '部署默认模型' : '当前工作区' }}</dd></div>
              <div class="workspace-model-endpoint"><dt>发送目标</dt><dd>{{ current.destination }}</dd></div>
            </dl>
            <div v-if="!editingModel" class="preferences-actions">
              <button ref="editModelTrigger" type="button" class="button" :disabled="modelBusy" @click="editModel">编辑配置</button>
              <button type="button" class="button" :disabled="modelBusy" @click="testModel">
                {{ modelState === 'testing' ? '正在测试连接…' : modelState === 'failed' ? '重试连接' : '测试连接' }}
              </button>
            </div>
          </div>
          <form v-if="editingModel" class="workspace-model-form" @submit.prevent="saveModel">
            <p v-if="configured" class="workspace-model-draft">{{ draftChanged ? '当前修改待测试和保存' : '编辑模型配置' }}</p>
            <p v-if="current.model_source === 'deployment'" class="muted">当前使用部署默认模型。下方可保存此工作区自己的配置。</p>
            <label class="field">模型服务
              <select v-model="modelProvider" :disabled="modelBusy">
                <option value="deepseek">DeepSeek 官方</option>
                <option value="custom">自定义接口</option>
              </select>
            </label>
            <p v-if="modelProvider === 'deepseek'" class="muted">模型 {{ deepSeekModel }}，发送目标 {{ deepSeekBase }}。</p>
            <div class="workspace-model-fields">
              <label v-if="modelProvider === 'custom'" class="field">API Base URL
                <input ref="baseField" v-model="modelBase" :disabled="modelBusy" maxlength="500" placeholder="https://api.example.com/v1"
                  inputmode="url" autocomplete="off" spellcheck="false" />
              </label>
              <label v-if="modelProvider === 'custom'" class="field">模型 ID
                <input v-model="modelId" :disabled="modelBusy" maxlength="160" placeholder="输入模型服务提供的 ID"
                  autocomplete="off" spellcheck="false" />
              </label>
              <label class="field workspace-model-secret">API Key
                <input ref="keyField" v-model="modelKey" :disabled="modelBusy || removeKey" type="password" maxlength="4096"
                  :placeholder="canKeepKey ? '已保存，留空沿用' : modelProvider === 'deepseek' ? '输入 DeepSeek API Key' : '输入 API Key（服务允许匿名访问时可留空）'"
                  autocomplete="off" aria-describedby="workspace-model-key-help" />
              </label>
            </div>
            <p id="workspace-model-key-help" class="muted">{{ current.model_key_saved && !canKeepKey
              ? '更换接口地址时请重新输入对应的密钥。' : '密钥加密保存在 Noema 服务端。' }}</p>
            <label v-if="modelProvider === 'custom' && canKeepKey && !modelKey" class="workspace-model-clear-key">
              <input v-model="removeKey" type="checkbox" :disabled="modelBusy" /> 移除已保存的 API Key
            </label>
            <p class="muted">连接测试会向模型服务发送固定测试短句。测试成功后可保存配置。</p>
            <div class="preferences-actions">
              <button type="button" class="button" :disabled="modelBusy || !canTestModel" @click="testModel">
                {{ modelState === 'testing' ? '正在测试连接…' : modelState === 'failed' ? '重试连接' : '测试连接' }}
              </button>
              <button type="submit" class="button primary" :disabled="modelBusy || !receipt">{{ savingModel ? '正在保存…' : '保存配置' }}</button>
              <button v-if="configured" type="button" class="button" :disabled="modelBusy" @click="closeModelEditor">取消编辑</button>
              <button v-if="configured && !confirmClear" type="button" class="text-link" :disabled="modelBusy"
                @click="confirmClear = true">停用模型</button>
              <a class="text-link" :href="guide" target="_blank" rel="noopener">模型配置指南 <ArrowUpRight :size="14" /></a>
            </div>
            <div v-if="confirmClear" class="workspace-model-confirm">
              <p>确认停用此工作区的模型服务？已保存的配置将被清除，原文检索和历史回答仍可使用。</p>
              <div class="preferences-actions">
                <button type="button" class="button" :disabled="modelBusy" @click="confirmClear = false">取消</button>
                <button type="button" class="button danger" :disabled="modelBusy" @click="clearModel">确认停用</button>
              </div>
            </div>
          </form>
          <p v-if="modelSaveError || modelState === 'failed'" class="error preferences-model-error" role="alert">{{ modelSaveError || modelNotice }}</p>
          <p v-else-if="modelNotice" class="preferences-success" role="status">{{ modelNotice }}</p>
        </div>
        <div v-if="readerReturn" class="preferences-actions">
          <RouterLink class="button" :to="readerReturn">返回阅读器</RouterLink>
        </div>
      </section>

      <section class="card preferences-card" aria-labelledby="appearance-title">
        <header class="preferences-header">
          <div><h2 id="appearance-title">通用与外观</h2><p>应用到当前浏览器，即时生效并自动保存。</p></div>
        </header>
        <fieldset class="preferences-theme">
          <legend>主题</legend>
          <div class="theme-choices">
            <label v-for="item in themes" :key="item.id" class="theme-choice" :class="'theme-' + item.id">
              <input v-model="theme" type="radio" name="doclab-theme-choice" :value="item.id" />
              <span class="theme-preview" aria-hidden="true"><i></i><span><b></b><b></b><b></b></span></span>
              <span class="theme-choice-label">{{ item.label }}</span>
            </label>
          </div>
        </fieldset>
        <div class="preferences-row">
          <div><label for="preference-density">紧凑布局</label><p id="preference-density-help">缩短列表和内容区的间距，在同一屏显示更多内容。</p></div>
          <input id="preference-density" v-model="density" class="preference-switch" type="checkbox" role="switch"
            true-value="compact" false-value="standard" aria-describedby="preference-density-help" />
        </div>
        <div class="preferences-row">
          <div><label for="preference-resume">恢复上次页码</label><p id="preference-resume-help">从资料库重新打开 PDF 时，继续阅读上次查看的页面。</p></div>
          <input id="preference-resume" v-model="resumeReading" class="preference-switch" type="checkbox" role="switch"
            true-value="on" false-value="off" aria-describedby="preference-resume-help" />
        </div>
        <div class="preferences-row">
          <div><label for="preference-zoom">默认 PDF 缩放</label><p id="preference-zoom-help">用于新打开的文档，阅读时仍可随时调整。</p></div>
          <select id="preference-zoom" v-model="readerZoom" aria-describedby="preference-zoom-help">
            <option value="fit">适应宽度</option><option value="100">100%</option><option value="125">125%</option>
          </select>
        </div>
        <p v-if="preferenceSaveError" class="error" role="alert">{{ preferenceSaveError }}</p>
        <p v-else-if="browserNotice" class="preferences-success" role="status">{{ browserNotice }}</p>
      </section>

      <section class="card preferences-card" aria-labelledby="ocr-title">
        <header class="preferences-header">
          <div><h2 id="ocr-title">文档与 OCR</h2><p>管理扫描页识别和文档检索。</p></div>
        </header>
        <template v-if="current">
          <div class="preferences-row">
            <div>
              <label v-if="current.ocr_languages.length" for="preference-ocr">默认识别语言</label>
              <h3 v-else>默认识别语言</h3>
              <p id="preference-ocr-help">{{ current.ocr_languages.length ? '用于在研究助手中识别扫描页。' : '请工作区管理员启用 OCR 和所需语言。' }}</p>
            </div>
            <select v-if="current.ocr_languages.length" id="preference-ocr" :value="language" :disabled="modelBusy"
              aria-describedby="preference-ocr-help" @change="saveLanguage">
              <option v-for="item in current.ocr_languages" :key="item" :value="item">{{ ocrNames[item] }}</option>
            </select>
            <span v-else class="preferences-value">未启用</span>
          </div>
          <p v-if="languageSaving || languageNotice" class="preferences-success" role="status">{{ languageSaving ? '正在保存识别语言…' : languageNotice }}</p>
          <p v-if="languageError" class="error" role="alert">{{ languageError }}</p>
          <div class="preferences-row">
            <div><h3>单次识别上限</h3><p>超过上限的 PDF 可先拆分为多份文档。</p></div>
            <span class="preferences-value">{{ current.ocr_max_pages }} 页</span>
          </div>
        </template>
        <p v-else class="preferences-message" :role="loading ? 'status' : undefined">{{ loading ? '正在读取识别设置…' : '暂时无法读取识别设置。' }}</p>
        <div class="preferences-row">
          <div><h3>文档索引</h3><p>在研究助手中按需建立索引。检测到可检索文本为空时，助手会提示查看 OCR 选项。</p></div>
          <RouterLink class="text-link" :to="{ name: 'library' }">管理文档 <ChevronRight :size="14" /></RouterLink>
        </div>
      </section>

      <section class="card preferences-card" aria-labelledby="privacy-title">
        <header class="preferences-header">
          <div><h2 id="privacy-title">隐私与安全</h2><p>查看文档在哪里处理，以及 AI 操作会发送哪些内容。</p></div>
        </header>
        <div class="preferences-row">
          <div><h3>文档处理与原文检索</h3><p>PDF 处理、OCR 和原文检索由运行 Noema 的服务端执行。</p></div>
          <span class="preferences-value">工作区服务端</span>
        </div>
        <div class="preferences-row">
          <div><h3>向模型服务发送内容</h3><p>使用 AI 问答、摘要或选区操作前，研究助手会显示目标和范围，并要求确认。</p></div>
          <RouterLink class="text-link" :to="{ name: 'settings', hash: '#model-service' }">查看发送目标 <ChevronRight :size="14" /></RouterLink>
        </div>
        <details class="preferences-privacy">
          <summary>发送范围</summary>
          <p>模型可能收到当前问题、选中文字、检索到的相关片段，以及续问时同一范围内最近两轮问答。实际目标取决于工作区配置，可以是本机模型，也可以是第三方服务。</p>
        </details>
      </section>

      <section class="card preferences-card" aria-labelledby="storage-title">
        <header class="preferences-header">
          <div><h2 id="storage-title">存储与数据</h2><p>统计当前工作区的文档、处理产物和可检索索引。</p></div>
          <button class="button" type="button" :disabled="storageLoading" @click="loadStorage">刷新用量</button>
        </header>
        <p v-if="storageLoading" class="preferences-message" role="status">正在统计工作区用量…</p>
        <p v-else-if="storageError" class="error" role="alert">{{ storageError }}
          <button class="text-link" type="button" @click="loadStorage">重试</button>
        </p>
        <dl v-else-if="storage" class="preferences-usage">
          <div><dt>原始 PDF</dt><dd><strong>{{ usage(storage.original_bytes) }}</strong><small>{{ storage.documents }} 份文档</small></dd></div>
          <div><dt>处理产物</dt><dd><strong>{{ usage(storage.artifact_bytes) }}</strong><small>{{ storage.artifacts }} 份文件</small></dd></div>
          <div><dt>文档索引</dt><dd><strong>{{ storage.indexed_documents }} 份</strong><small>{{ storage.index_chunks }} 个可检索片段</small></dd></div>
        </dl>
        <div class="preferences-actions preferences-data-actions">
          <RouterLink class="button" :to="{ name: 'library' }">资料库</RouterLink>
          <RouterLink class="button" :to="{ name: 'tasks' }">处理产物</RouterLink>
          <RouterLink class="button" :to="{ name: 'notes' }">笔记</RouterLink>
        </div>
        <div class="preferences-row">
          <div><h3>数据备份与恢复</h3><p>由工作区管理员使用部署工具操作。</p></div>
          <a class="text-link" :href="project + '/blob/main/docs/deployment.md#备份与验证恢复'" target="_blank" rel="noopener">备份与恢复说明 <ArrowUpRight :size="14" /></a>
        </div>
      </section>

      <section class="card preferences-card" aria-labelledby="about-title">
        <header class="preferences-header">
          <div class="preferences-brand"><BrandLogo symbol /><div><h2 id="about-title">关于 Noema</h2><p>智能阅读与知识空间</p></div></div>
          <span v-if="current?.version" class="service-badge">v{{ current.version }}</span>
        </header>
        <div v-if="current?.storage === 'local'" class="preferences-row">
          <h3>运行方式</h3><span class="preferences-value">本地工作区存储</span>
        </div>
        <div class="preferences-row">
          <h3>项目许可</h3><span class="preferences-value">待声明</span>
        </div>
        <div class="preferences-about-links">
          <a class="text-link" :href="project + '#演示流程'" target="_blank" rel="noopener">使用文档 <ArrowUpRight :size="14" /></a>
          <a class="text-link" :href="project + '/issues'" target="_blank" rel="noopener">问题反馈 <ArrowUpRight :size="14" /></a>
          <a class="text-link" :href="project" target="_blank" rel="noopener">项目仓库 <ArrowUpRight :size="14" /></a>
        </div>
      </section>
    </div>
  </div>
</template>
