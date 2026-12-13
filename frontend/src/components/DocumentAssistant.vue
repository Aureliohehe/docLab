<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { ArrowUpRight, BookOpen, ChevronDown, CircleCheck, Copy, FileSearch, FileText, History, LoaderCircle, MessageCircle, NotebookPen, PanelRight, PictureInPicture2, Plus, RefreshCw, ScanText, Send, Sparkles, Square, X } from 'lucide-vue-next'
import { useRouter } from 'vue-router'
import { api, ApiError, dateLabel, json, message, ocrNames, streamAnalysis } from '../api'
import type { AnalysisEvent, AnalysisInput, Conversation, Evidence, IndexStatus, NoteRecord, SavedAnswer, WorkspaceSettings } from '../api'
import { useWorkspace } from '../store'
import { renderAnswer } from '../markdown'
import BrandArt from './BrandArt.vue'
import BrandLogo from './BrandLogo.vue'

const props = defineProps<{ id: string; page: number; pages: number; focusMode?: string; floating: boolean;
  selection?: { text: string; page: number; action: 'explain' | 'translate' | 'question' } }>()
const emit = defineEmits<{ jump: [page: number]; float: []; close: [] }>()
const store = useWorkspace()
const router = useRouter()
const index = ref<IndexStatus>()
const indexed = computed(() => Boolean(index.value?.chunk_count))
const processing = computed(() => index.value?.status === 'running' || index.value?.status === 'queued')
const config = ref<{ available: boolean; destination: string | null; revision?: string }>()
const indexError = ref('')
const configError = ref('')
const settingsError = ref('')
const syncingIndex = ref(false)
const question = ref('')
const scope = ref<'all' | 'page'>('all')
const consent = ref(false)
const questionControl = ref<HTMLTextAreaElement>()
const consentControl = ref<HTMLInputElement>()
const indexControl = ref<HTMLButtonElement>()
const ocrControl = ref<HTMLButtonElement>()
const summaryControl = ref<HTMLButtonElement>()
const selectionControl = ref<HTMLButtonElement>()
const readingStatus = ref<HTMLDetailsElement>()
const transcript = ref<HTMLElement>()
const results = ref<HTMLElement>()
const copyFeedback = ref('')
let followAnswer = false
let scrollFrame = 0
let outputFrame = 0
let pendingText = ''
const activity = ref<'search' | 'analysis' | null>(null)
const error = ref('')
const notice = ref('')
const output = ref<Array<string | Evidence>>([])
const sources = ref<Evidence[]>([])
const coverage = ref<{ sent_chunks: number; total_chunks: number }>()
const resultScope = ref('')
const resultTitle = ref('')
const resultQuestion = ref('')
const conversations = ref<Conversation[]>([])
const conversation = ref('')
const turns = ref<SavedAnswer[]>([])
const historyError = ref('')
const historyBusy = ref(false)
const savedId = ref('')
const savingNote = ref(false)
const settings = ref<WorkspaceSettings>()
const ocrOverLimit = computed(() => settings.value && props.pages > settings.value.ocr_max_pages)
const selectedAction = ref<typeof props.selection>()
const targetLanguage = ref<'中文' | 'English'>('中文')
type AssistantMode = 'question' | 'search' | 'summary'
const tabs = [
  { id: 'question', label: '智能问答', icon: MessageCircle },
  { id: 'search', label: '原文检索', icon: FileSearch },
  { id: 'summary', label: '文档摘要', icon: FileText },
] as const
const mode = ref<AssistantMode>(props.focusMode === 'summary' ? 'summary' : 'question')
const resultMode = ref<AssistantMode>('question')
const showResult = computed(() => Boolean(resultTitle.value) && resultMode.value === mode.value)
const showConsent = computed(() => mode.value !== 'search' && Boolean(config.value?.destination) && indexed.value)
const approvedDestination = ref('')
const failedRequest = ref<{ input: AnalysisInput; local: boolean; destination?: string | null; revision?: string }>()
const canRetry = computed(() => {
  const request = failedRequest.value
  if (!request || activity.value || !indexed.value) return false
  return request.local || Boolean(consent.value && request.destination === approvedDestination.value &&
    request.destination === config.value?.destination && request.revision === config.value?.revision)
})
const titles = { question: 'AI 回答', summary: '文档总结', explain: '选区解释', translate: '选区翻译' }
const answerHtml = computed(() => renderAnswer(output.value))

function resultEnd() {
  if (!transcript.value || !results.value) return 0
  return results.value.getBoundingClientRect().bottom - transcript.value.getBoundingClientRect().bottom
}

function trackScroll() {
  followAnswer = resultEnd() <= 64
}

function revealAnswer() {
  if (!activity.value || !followAnswer || scrollFrame) return
  scrollFrame = requestAnimationFrame(() => {
    scrollFrame = 0
    if (followAnswer && transcript.value) transcript.value.scrollTop += Math.max(0, resultEnd() + 8)
  })
}

async function copyAnswer() {
  const text = output.value.map((part) => typeof part === 'string' ? part : `[第 ${part.page_number} 页]`).join('')
  try {
    await navigator.clipboard.writeText(text)
    copyFeedback.value = '已复制回答'
  } catch {
    copyFeedback.value = '无法访问剪贴板，请选中文字后复制。'
  }
}

watch(answerHtml, revealAnswer, { flush: 'post' })

function citationClick(event: MouseEvent) {
  const button = (event.target as HTMLElement).closest<HTMLButtonElement>('button[data-citation]')
  const item = button && output.value[Number(button.dataset.citation)]
  if (item && typeof item !== 'string') emit('jump', item.page_number)
}

watch([() => props.focusMode, indexControl, ocrControl], ([focus, indexButton, ocrButton]) => {
  if (focus === 'ocr' && readingStatus.value) readingStatus.value.open = true
  const control = focus === 'ocr' ? ocrButton : focus === 'index' ? indexButton : undefined
  if (focus === 'index' && indexed.value && readingStatus.value) readingStatus.value.open = true
  if (control?.getClientRects().length) control.focus({ preventScroll: true })
}, { flush: 'post', immediate: true })

watch([() => props.focusMode, () => index.value?.chunk_count, () => config.value?.destination], async ([mode]) => {
  if (!mode || !index.value || !config.value || mode === 'ocr' || mode === 'index' || (mode === 'translate' && indexed.value)) return
  await nextTick()
  const control = indexed.value ? mode === 'summary' ? consentControl.value ?? summaryControl.value : questionControl.value : indexControl.value
  if (control?.getClientRects().length) control.focus({ preventScroll: true })
})

watch(() => props.focusMode, (focus) => {
  if (focus === 'summary' || focus === 'question') mode.value = focus
})
watch(() => props.selection, async (selection) => {
  if (!selection) return
  selectedAction.value = selection
  mode.value = 'question'
  if (selection.action === 'question') question.value = ''
  await nextTick()
  const control = indexed.value
    ? questionControl.value ?? (consent.value ? selectionControl.value : consentControl.value)
    : indexControl.value
  control?.focus()
}, { immediate: true })
watch(consent, (allowed) => {
  approvedDestination.value = allowed ? config.value?.destination || '' : ''
  if (allowed && document.activeElement === consentControl.value) {
    consentControl.value?.closest('details')?.querySelector('summary')?.focus()
  }
})

async function openMode(next: AssistantMode, prompt?: string) {
  mode.value = next
  if (prompt) question.value = prompt
  await nextTick()
  const field = next === 'summary' ? consentControl.value ?? summaryControl.value : questionControl.value
  const control = indexed.value ? field : indexControl.value
  control?.focus()
}

async function loadHistory() {
  historyError.value = ''
  try {
    conversations.value = await api<Conversation[]>(`/documents/${props.id}/conversations`)
  } catch (cause) { historyError.value = message(cause) }
}

function replay(answer: SavedAnswer) {
  copyFeedback.value = ''
  savedId.value = answer.id
  output.value = answer.parts
  sources.value = [...new Map(answer.parts.flatMap((part) => typeof part === 'string' ? [] : [[part.id, part] as const])).values()]
  coverage.value = answer
  resultScope.value = answer.page ? `第 ${answer.page} 页` : '整份文档'
  resultTitle.value = titles[answer.mode]
  resultMode.value = answer.mode === 'summary' ? 'summary' : 'question'
  mode.value = resultMode.value
  resultQuestion.value = answer.question
  notice.value = ''
  error.value = ''
  failedRequest.value = undefined
}

async function loadConversation(id: string, display = true) {
  historyError.value = ''
  historyBusy.value = true
  try {
    const history = await api<{ answers: SavedAnswer[] }>(`/documents/${props.id}/conversations/${id}`)
    conversation.value = id
    turns.value = history.answers
    if (display && turns.value[0]) replay(turns.value[0])
  } catch (cause) { historyError.value = message(cause) }
  finally { historyBusy.value = false }
}

function newConversation() {
  conversation.value = ''
  savedId.value = ''
  turns.value = []
  resultTitle.value = ''
  failedRequest.value = undefined
  question.value = ''
}

async function saveNote() {
  if (!savedId.value || savingNote.value) return
  savingNote.value = true
  error.value = ''
  try {
    const note = await api<NoteRecord>(`/notes/from-answer/${savedId.value}`, { method: 'POST' })
    await router.push({ name: 'notes', query: { id: note.id, document: props.id } })
  } catch (cause) { error.value = message(cause) }
  finally { savingNote.value = false }
}
let timer: ReturnType<typeof setTimeout>
let controller: AbortController | undefined
let closed = false

async function loadConfig() {
  configError.value = ''
  try {
    const previous = config.value
    config.value = await api('/assistant/config')
    if (config.value?.destination !== approvedDestination.value || config.value?.revision !== previous?.revision) consent.value = false
  } catch (cause) {
    configError.value = message(cause)
  }
}

async function loadSettings() {
  settingsError.value = ''
  try { settings.value = await api<WorkspaceSettings>('/settings') }
  catch (cause) { settingsError.value = message(cause) }
}

async function loadIndex(method = 'GET', ocr = false) {
  if (syncingIndex.value) return
  clearTimeout(timer)
  syncingIndex.value = true
  indexError.value = ''
  try {
    const previous = index.value?.status
    const next = await api<IndexStatus>(`/documents/${props.id}/index${ocr ? '?method=ocr' : ''}`, { method })
    if (closed) return
    index.value = next
    if (method === 'POST' || next.status !== previous && (previous === 'running' || previous === 'queued')) {
      void store.refreshTasks().catch(() => {})
    }
  } catch (cause) {
    if (!closed) indexError.value = message(cause)
  } finally {
    syncingIndex.value = false
    if (!closed && processing.value) timer = setTimeout(loadIndex, 1100)
  }
}

function stop() {
  controller?.abort()
}

function flushOutput() {
  cancelAnimationFrame(outputFrame)
  outputFrame = 0
  if (!pendingText) return
  const last = output.value.at(-1)
  if (typeof last === 'string') output.value[output.value.length - 1] = last + pendingText
  else output.value.push(pendingText)
  pendingText = ''
}

function append(event: AnalysisEvent) {
  if (event.kind === 'delta') {
    pendingText += event.text
    if (!outputFrame) outputFrame = requestAnimationFrame(flushOutput)
    return
  }
  flushOutput()
  switch (event.kind) {
    case 'citation':
      output.value.push(event)
      if (!sources.value.some((item) => item.id === event.id)) sources.value.push(event)
      break
    case 'coverage':
      coverage.value = event
      break
    case 'empty':
      notice.value = event.message
      break
    case 'done':
      if (event.answer_id && event.conversation_id) {
        savedId.value = event.answer_id
        conversation.value = event.conversation_id
        void loadConversation(event.conversation_id, false)
        void loadHistory()
      }
      break
  }
}

async function execute(mode: AnalysisInput['mode'], local = false) {
  if (activity.value || !indexed.value || mode === 'question' && !question.value.trim()) return
  const destination = config.value?.destination
  if (!local && (!consent.value || !destination || approvedDestination.value !== destination)) return
  const selection = !local && (mode === 'explain' || mode === 'translate' || mode === 'question' && selectedAction.value?.action === 'question')
    ? selectedAction.value : undefined
  if ((mode === 'explain' || mode === 'translate') && !selection) return
  const prompt = question.value.trim()
  const input: AnalysisInput = { mode, question: mode === 'question'
    ? selection ? `问题：${prompt}\n\n选中文本：${selection.text}`.slice(0, 1000) : prompt : '',
    page: selection?.page ?? (scope.value === 'page' ? props.page : null),
    conversation_id: conversation.value || undefined,
    selected_text: mode === 'explain' || mode === 'translate' ? selection?.text : undefined, target_language: targetLanguage.value }
  await send(input, local)
}

function retryResult() {
  const request = failedRequest.value
  if (request && canRetry.value) void send(request.input, request.local)
}

async function send(input: AnalysisInput, local: boolean) {
  const destination = config.value?.destination
  const revision = config.value?.revision
  failedRequest.value = undefined
  copyFeedback.value = ''
  const { mode } = input
  resultScope.value = input.page ? `第 ${input.page} 页` : '整份文档'
  resultTitle.value = local ? '原文检索结果' : titles[mode]
  resultMode.value = local ? 'search' : mode === 'summary' ? 'summary' : 'question'
  resultQuestion.value = input.question
  savedId.value = ''
  output.value = []
  sources.value = []
  notice.value = ''
  error.value = ''
  coverage.value = undefined
  activity.value = local ? 'search' : 'analysis'
  followAnswer = !local
  void nextTick(() => {
    if (local) results.value?.scrollIntoView({ block: 'nearest', inline: 'nearest' })
    else revealAnswer()
  })
  controller = new AbortController()
  try {
    if (local) {
      const result = await api<{ sources: Evidence[] }>(`/documents/${props.id}/evidence`, {
        ...json('POST', input), signal: controller.signal,
      })
      sources.value = result.sources
      if (!result.sources.length) notice.value = '没有找到匹配片段。试试文档中的专有名词，或切换到整份文档。'
    } else if (destination) {
      await streamAnalysis(props.id, input, destination, controller.signal, append, revision)
    }
  } catch (cause) {
    if (!closed) {
      flushOutput()
      if (controller.signal.aborted) notice.value = local ? '已停止检索。' : '已停止生成。'
      else {
        error.value = message(cause)
        if (cause instanceof ApiError && cause.code === 'model_destination_changed') {
          consent.value = false
          void loadConfig()
        } else if (!savedId.value) {
          failedRequest.value = { input, local, destination, revision }
        }
        if (output.value.length) notice.value = '以下为未完成的回答。'
      }
    }
  } finally {
    if (!closed) flushOutput()
    activity.value = null
    controller = undefined
  }
}

onMounted(() => {
  void loadConfig()
  void loadIndex()
  void loadHistory()
  void loadSettings()
})
onUnmounted(() => {
  closed = true
  clearTimeout(timer)
  cancelAnimationFrame(scrollFrame)
  cancelAnimationFrame(outputFrame)
  stop()
})
</script>

<template>
  <aside class="assistant-panel" aria-label="研究助手">
    <header class="assistant-header">
      <BrandLogo symbol />
      <h2><span translate="no">Noema</span> 研究助手</h2>
      <div class="assistant-window-actions">
        <slot name="handle" />
        <button type="button" class="icon-btn" :aria-label="floating ? '停靠研究助手' : '悬浮研究助手'"
          :title="floating ? '停靠研究助手' : '悬浮研究助手'" @click="emit('float')">
          <PanelRight v-if="floating" :size="17" /><PictureInPicture2 v-else :size="17" />
        </button>
        <button type="button" class="icon-btn" aria-label="收起研究助手" title="收起研究助手" @click="emit('close')"><X :size="17" /></button>
      </div>
    </header>

    <div class="assistant-modes" role="group" aria-label="助手模式">
      <button v-for="tab in tabs" :key="tab.id" type="button" :aria-pressed="mode === tab.id" :disabled="Boolean(activity)" :title="tab.label"
        @click="mode = tab.id"><component :is="tab.icon" :size="15" />{{ tab.label }}</button>
    </div>

    <div ref="transcript" class="assistant-body" @scroll.passive="trackScroll">
      <details ref="readingStatus" class="reading-status">
        <summary>
          <LoaderCircle v-if="processing || !index && syncingIndex" :size="15" class="reading-spinner" />
          <CircleCheck v-else-if="indexed" :size="15" class="reading-ready" />
          <span v-else class="reading-status-dot"></span>
          <span role="status">{{ !index && syncingIndex ? '正在读取文档状态…' : processing ? index?.status === 'queued' ? '等待整理文档…' : '正在分析文档…'
            : indexed ? '文档已就绪' : index?.status === 'succeeded' ? '未检测到可检索文本' : index?.status === 'failed' ? '文档分析失败' : '尚未建立索引' }}</span>
          <small v-if="indexed && !processing">{{ pages }} 页 · {{ index?.chunk_count }} 个片段</small>
          <ChevronDown :size="14" class="reading-chevron" />
        </summary>
        <div class="reading-status-details">
          <p v-if="index?.error || indexError" class="error" role="alert">{{ indexError || index?.error }}</p>
          <p v-if="processing" class="muted">完成后即可检索和引用文档内容。</p>
          <button v-if="indexError" type="button" class="button" @click="loadIndex()">重试读取状态</button>
          <button v-if="indexed && !processing" ref="indexControl" type="button" class="button" :disabled="syncingIndex || Boolean(activity)" @click="loadIndex('POST')"><RefreshCw :size="14" /> 重建索引</button>
          <button v-if="!processing && settings?.ocr_language && !ocrOverLimit" ref="ocrControl" type="button" class="button"
            :disabled="syncingIndex || Boolean(activity)" @click="loadIndex('POST', true)"><ScanText :size="14" /> OCR 识别扫描页</button>
          <p v-if="settings?.ocr_language" class="muted">{{ ocrNames[settings.ocr_language] }} · 最多 {{ settings.ocr_max_pages }} 页</p>
          <p v-if="settings?.ocr_language && ocrOverLimit" class="muted">
            这份 PDF 有 {{ pages }} 页，超出 OCR 页数限制。请先
            <RouterLink class="text-link" :to="{ name: 'tools', query: { op: 'split', document: id } }">拆分 PDF</RouterLink>，再导入需要识别的产物。
          </p>
          <p v-if="settingsError" class="error" role="alert">{{ settingsError }} <button type="button" class="text-link" @click="loadSettings">重试</button></p>
        </div>
      </details>
      <div v-if="!indexed && !processing && index" class="assistant-prepare">
        <p>{{ index.status === 'succeeded' ? '如果这是扫描版 PDF，可使用 OCR 提取文字。' : '提取文档文字后，即可搜索并定位原文。' }}</p>
        <button v-if="index.status !== 'succeeded'" ref="indexControl" type="button" class="button" :disabled="syncingIndex" @click="loadIndex('POST')">建立索引</button>
        <button v-else-if="settings?.ocr_language" type="button" class="button" @click="readingStatus && (readingStatus.open = true); ocrControl?.focus()">查看 OCR 选项</button>
      </div>
      <p v-if="focusMode === 'translate' && !selectedAction && mode === 'question'" class="assistant-guidance">在 PDF 中选中文字，再点击「翻译」。</p>
      <p v-if="mode !== 'search' && configError" class="error" role="alert">{{ configError }} <button type="button" class="text-link" @click="loadConfig">重试</button></p>
      <div v-else-if="mode !== 'search' && config && !config.available" class="assistant-model-link">
        <p>模型服务未配置</p>
        <RouterLink class="text-link" :to="{ name: 'settings', hash: '#model-service', query: { document: id, page, assistant: mode } }">
          配置 AI 模型 <ArrowUpRight :size="14" />
        </RouterLink>
        <button type="button" class="text-link" @click="openMode('search')">使用原文检索</button>
      </div>

      <section v-if="!showResult" class="assistant-start" :aria-label="mode === 'question' ? '阅读任务' : undefined">
        <template v-if="mode === 'question' && !selectedAction">
          <div class="assistant-welcome">
            <div><h3>深入理解这篇文档</h3><p>提问、梳理思路，或从原文查找依据。</p></div>
            <BrandArt kind="understand" />
          </div>
          <div class="assistant-prompts">
            <button type="button" @click="openMode('summary')"><FileText :size="16" /><span>总结这篇文档<small>了解核心观点与贡献</small></span><ArrowUpRight :size="14" /></button>
            <button type="button" @click="openMode('question', '文档提出了哪些核心方法？请结合原文解释。')"><Sparkles :size="16" /><span>解释核心方法<small>理解关键术语和做法</small></span><ArrowUpRight :size="14" /></button>
            <button type="button" @click="openMode('search', '实验结果')"><FileSearch :size="16" /><span>查找实验结果<small>定位数据和原文依据</small></span><ArrowUpRight :size="14" /></button>
            <button type="button" @click="openMode('question', '请梳理文档结构，说明各部分如何展开。')"><BookOpen :size="16" /><span>梳理文档结构<small>掌握章节之间的关系</small></span><ArrowUpRight :size="14" /></button>
          </div>
        </template>
        <template v-else-if="mode === 'search'">
          <h3>查找文档原文</h3><p>输入关键词，查看匹配片段并跳回对应页。</p>
        </template>
        <template v-else-if="mode === 'summary'">
          <h3>提炼文档要点</h3><p>生成带原文引用的摘要，也可以只总结当前页。</p>
        </template>
      </section>
    <section v-if="showResult" ref="results" class="assistant-result" aria-label="研究助手结果">
      <div class="section-head">
        <h3>{{ resultTitle }}</h3>
        <div class="assistant-result-actions">
          <span class="status">{{ resultScope }}</span>
          <button v-if="output.length && !activity" type="button" class="icon-btn" title="复制回答" aria-label="复制回答" @click="copyAnswer"><Copy :size="15" /></button>
          <button v-if="savedId" type="button" class="button" :disabled="savingNote || Boolean(activity)" @click="saveNote">
            <NotebookPen :size="15" /> {{ savingNote ? '正在保存…' : '保存为笔记' }}
          </button>
        </div>
      </div>
      <p v-if="resultQuestion && resultTitle === 'AI 回答'" class="assistant-user-message">{{ resultQuestion }}</p>
      <div v-if="activity" class="assistant-progress">
        <span class="assistant-progress-label" role="status">
          <span class="assistant-pulse" aria-hidden="true"></span>
          {{ activity === 'search' ? '正在查找原文…' : output.length ? '正在生成…' : '正在连接模型…' }}
        </span>
        <button class="button" type="button" @click="stop"><Square :size="13" /> 停止</button>
      </div>
      <p v-if="error" class="error" role="alert">
        {{ error }} <button v-if="canRetry" type="button" class="text-link" @click="retryResult">重试本次请求</button>
      </p>
      <p v-if="copyFeedback" role="status" class="muted">{{ copyFeedback }}</p>
      <p v-if="notice" role="status" class="muted">{{ notice }}</p>
      <div v-if="output.length" class="assistant-answer markdown-body" v-html="answerHtml" @click="citationClick"></div>
      <p v-if="coverage && coverage.sent_chunks < coverage.total_chunks && resultMode === 'summary'" class="muted">
        摘要依据所选范围抽取的 {{ coverage.sent_chunks }} 个原文片段。
      </p>
      <div v-if="sources.length" class="evidence-list">
        <h3><BookOpen :size="15" /> {{ resultTitle === '原文检索结果' ? '匹配片段' : '原文引用' }}</h3>
        <article v-for="item in sources" :key="item.chunk_id" class="evidence-card">
          <div><strong>{{ item.id }}</strong><button class="text-link" @click="emit('jump', item.page_number)">第 {{ item.page_number }} 页 <ArrowUpRight :size="14" /></button></div>
          <details><summary>查看原文</summary><p>{{ item.content }}</p></details>
        </article>
      </div>
    </section>
    <details class="assistant-history" :open="conversation ? true : undefined">
      <summary><History :size="15" /> 会话历史</summary>
      <button class="button" :disabled="Boolean(activity) || historyBusy" @click="newConversation"><Plus :size="14" /> 新会话</button>
      <p v-if="historyError" class="error" role="alert">{{ historyError }} <button class="text-link" @click="loadHistory">重试</button></p>
      <p v-if="!conversations.length" class="muted">完成的 AI 回答会显示在这里。</p>
      <label v-else class="field">会话
        <select :value="conversation" aria-label="选择会话" :disabled="historyBusy || Boolean(activity)"
          @change="($event.target as HTMLSelectElement).value ? loadConversation(($event.target as HTMLSelectElement).value) : newConversation()">
          <option value="">新会话</option>
          <option v-for="item in conversations" :key="item.id" :value="item.id">{{ item.title }}</option>
        </select>
      </label>
      <button v-for="turn in turns" :key="turn.id" class="history-turn" :class="{ selected: turn.id === savedId }"
        :disabled="Boolean(activity)" @click="replay(turn)"><strong>{{ turn.question }}</strong><small>{{ dateLabel(turn.created_at) }}</small></button>
    </details>

    </div>
    <form v-if="indexed && (mode === 'search' || config?.available)" class="assistant-composer"
      @submit.prevent="mode === 'search' ? execute('question', true) : mode === 'summary' ? execute('summary') : execute('question')">
      <div v-if="mode === 'question' && selectedAction" class="selection-prompt">
        <div class="section-head"><strong>第 {{ selectedAction.page }} 页选区</strong><button type="button" class="text-link" @click="selectedAction = undefined">清除选区</button></div>
        <blockquote>{{ selectedAction.text }}</blockquote>
        <label v-if="selectedAction.action === 'translate'" class="field">翻译目标语言
          <select v-model="targetLanguage" aria-label="翻译目标语言"><option>中文</option><option>English</option></select>
        </label>
      </div>
      <div class="assistant-input">
        <textarea v-if="mode !== 'summary' && (mode === 'search' || !selectedAction || selectedAction.action === 'question')" ref="questionControl"
          v-model="question" aria-label="问题或关键词" rows="2" :maxlength="mode === 'question' && selectedAction ? 480 : 1000"
          :placeholder="mode === 'search' ? '搜索关键词或术语…' : selectedAction ? '你想了解这段原文的什么？' : '关于这篇文档，你想了解什么？'"
          @keydown.ctrl.enter.prevent="mode === 'search' ? execute('question', true) : execute('question')"
          @keydown.meta.enter.prevent="mode === 'search' ? execute('question', true) : execute('question')" />
        <div class="composer-actions">
          <select v-if="mode !== 'question' || !selectedAction" v-model="scope" aria-label="检索范围">
            <option value="all">整份文档</option><option value="page">当前页（第 {{ page }} 页）</option>
          </select>
          <span v-else class="muted">第 {{ selectedAction.page }} 页</span>
          <button v-if="mode === 'search'" class="button primary" :disabled="!question.trim() || Boolean(activity)"><FileSearch :size="14" /> 查找原文</button>
          <button v-else-if="mode === 'summary'" ref="summaryControl" class="button primary" :disabled="!consent || Boolean(activity)"><Sparkles :size="14" /> 总结</button>
          <button v-else-if="selectedAction && selectedAction.action !== 'question'" ref="selectionControl" type="button" class="button primary"
            :disabled="!consent || Boolean(activity)" @click="execute(selectedAction.action)">
            {{ selectedAction.action === 'explain' ? '解释选区' : '翻译选区' }}
          </button>
          <button v-else class="button primary" :disabled="!consent || !question.trim() || Boolean(activity)"><Send :size="14" /> 向 AI 提问</button>
        </div>
      </div>
      <div v-if="showConsent" class="assistant-privacy">
        <p class="privacy-destination">发送至 <strong :title="config?.destination ?? undefined">{{ config?.destination }}</strong></p>
        <details :open="!consent">
          <summary>{{ consent ? '已授权 · 查看范围或撤销' : '发送前确认' }}</summary>
          <label class="consent">
            <input ref="consentControl" v-model="consent" type="checkbox" />
            <span>允许将本轮问题、所选文字和检索范围内的相关原文片段发送到上述服务。继续提问时还会发送同一范围内最近两轮问答。</span>
          </label>
        </details>
      </div>
      <p v-else class="composer-hint">在本地检索 · 可跳回原文</p>
    </form>
  </aside>
</template>
