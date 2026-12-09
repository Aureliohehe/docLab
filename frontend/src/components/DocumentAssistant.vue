<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { ArrowUpRight, BookOpen, Database, FileSearch, History, NotebookPen, Plus, RefreshCw, ScanText, Send, Sparkles, Square } from 'lucide-vue-next'
import { useRouter } from 'vue-router'
import TaskStatus from './TaskStatus.vue'
import { api, dateLabel, json, message, ocrNames, streamAnalysis } from '../api'
import type { AnalysisEvent, AnalysisInput, Conversation, Evidence, IndexStatus, NoteRecord, SavedAnswer, WorkspaceSettings } from '../api'
import { useWorkspace } from '../store'
import { renderAnswer } from '../markdown'

const props = defineProps<{ id: string; page: number; pages: number; focusMode?: string;
  selection?: { text: string; page: number; action: 'explain' | 'translate' } }>()
const emit = defineEmits<{ jump: [page: number] }>()
const store = useWorkspace()
const router = useRouter()
const index = ref<IndexStatus>()
const config = ref<{ available: boolean; destination: string | null }>()
const indexError = ref('')
const configError = ref('')
const syncingIndex = ref(false)
const question = ref('')
const scope = ref<'all' | 'page'>('all')
const consent = ref(false)
const questionControl = ref<HTMLTextAreaElement>()
const consentControl = ref<HTMLInputElement>()
const indexControl = ref<HTMLButtonElement>()
const ocrControl = ref<HTMLButtonElement>()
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
const titles = { question: 'AI 回答', summary: '文档总结', explain: '选区解释', translate: '选区翻译' }
const answerHtml = computed(() => renderAnswer(output.value))

function citationClick(event: MouseEvent) {
  const button = (event.target as HTMLElement).closest<HTMLButtonElement>('button[data-citation]')
  const item = button && output.value[Number(button.dataset.citation)]
  if (item && typeof item !== 'string') emit('jump', item.page_number)
}

watch([() => props.focusMode, indexControl, ocrControl], ([mode, indexButton, ocrButton]) => {
  const control = mode === 'ocr' ? ocrButton : mode === 'index' ? indexButton : undefined
  if (control?.getClientRects().length) control.focus({ preventScroll: true })
}, { flush: 'post' })

watch([() => props.focusMode, () => index.value?.chunk_count, () => config.value?.destination], async ([mode]) => {
  if (!mode || !index.value || !config.value || mode === 'ocr' || mode === 'index' || (mode === 'translate' && indexed.value)) return
  await nextTick()
  const control = indexed.value ? mode === 'summary' && consentControl.value ? consentControl.value : questionControl.value : indexControl.value
  if (control?.getClientRects().length) control.focus({ preventScroll: true })
})

watch(() => props.selection, (selection) => { selectedAction.value = selection })

async function loadHistory() {
  historyError.value = ''
  try {
    conversations.value = await api<Conversation[]>(`/documents/${props.id}/conversations`)
  } catch (cause) { historyError.value = message(cause) }
}

function replay(answer: SavedAnswer) {
  savedId.value = answer.id
  output.value = answer.parts
  sources.value = [...new Map(answer.parts.flatMap((part) => typeof part === 'string' ? [] : [[part.id, part] as const])).values()]
  coverage.value = answer
  resultScope.value = answer.page ? `第 ${answer.page} 页` : '整份文档'
  resultTitle.value = titles[answer.mode]
  resultQuestion.value = answer.question
  notice.value = ''
  error.value = ''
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
const indexed = computed(() => Boolean(index.value?.chunk_count))
const processing = computed(() => index.value?.status === 'running' || index.value?.status === 'queued')
let timer: ReturnType<typeof setTimeout>
let controller: AbortController | undefined
let closed = false

async function loadConfig() {
  configError.value = ''
  try {
    config.value = await api('/assistant/config')
  } catch (cause) {
    configError.value = message(cause)
  }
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

function append(event: AnalysisEvent) {
  switch (event.kind) {
    case 'delta': {
      const last = output.value.at(-1)
      if (typeof last === 'string') output.value[output.value.length - 1] = last + event.text
      else output.value.push(event.text)
      break
    }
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
  if (!local && (!consent.value || !destination)) return
  const selection = mode === 'explain' || mode === 'translate' ? selectedAction.value : undefined
  if ((mode === 'explain' || mode === 'translate') && !selection) return
  const input: AnalysisInput = { mode, question: mode === 'question' ? question.value.trim() : '',
    page: selection?.page ?? (scope.value === 'page' ? props.page : null),
    conversation_id: conversation.value || undefined,
    selected_text: selection?.text, target_language: targetLanguage.value }
  resultScope.value = input.page ? `第 ${input.page} 页` : '整份文档'
  resultTitle.value = local ? '原文检索结果' : titles[mode]
  resultQuestion.value = input.question
  savedId.value = ''
  output.value = []
  sources.value = []
  notice.value = ''
  error.value = ''
  coverage.value = undefined
  activity.value = local ? 'search' : 'analysis'
  controller = new AbortController()
  try {
    if (local) {
      const result = await api<{ sources: Evidence[] }>(`/documents/${props.id}/evidence`, {
        ...json('POST', input), signal: controller.signal,
      })
      sources.value = result.sources
      if (!result.sources.length) notice.value = '没有找到匹配片段。试试文档中的专有名词，或切换到整份文档。'
    } else if (destination) {
      await streamAnalysis(props.id, input, destination, controller.signal, append)
    }
  } catch (cause) {
    if (!closed) {
      if (controller.signal.aborted) notice.value = '已停止生成。'
      else {
        error.value = message(cause)
        if (output.value.length) notice.value = '以下为未完成的回答。'
      }
    }
  } finally {
    activity.value = null
    controller = undefined
  }
}

onMounted(() => {
  void loadConfig()
  void loadIndex()
  void loadHistory()
  void api<WorkspaceSettings>('/settings').then((value) => { settings.value = value })
    .catch((cause) => { configError.value = message(cause) })
})
onUnmounted(() => {
  closed = true
  clearTimeout(timer)
  stop()
})
</script>

<template>
  <aside class="assistant-panel" aria-label="文档助手">
    <div class="assistant-header">
      <Sparkles :size="17" aria-hidden="true" /><h2>文档助手</h2>
    </div>
    <p v-if="focusMode === 'translate' && !selectedAction" class="assistant-guidance">在 PDF 中选中文字，点击阅读区上方的「翻译」。</p>
    <p v-if="focusMode === 'summary' && indexed && config?.available" class="assistant-guidance">选择检索范围并确认发送后，点击「总结」。</p>

    <section class="assistant-index">
      <div class="section-head"><h3><Database :size="15" /> 文档索引</h3><TaskStatus v-if="processing && index" :status="index.status === 'running' ? 'running' : 'queued'" />
        <span v-else-if="indexed" class="status succeeded"><i></i> {{ index?.chunk_count }} 个片段</span>
      </div>
      <p v-if="!index && syncingIndex" role="status" class="muted">正在读取索引状态…</p>
      <p v-else-if="!indexed && !processing && !indexError && !index?.error" class="muted">按页提取正文，建立本地检索索引。</p>
      <p v-if="indexError || index?.error" class="error" role="alert">{{ indexError || index?.error }}</p>
      <button v-if="indexError && !index" type="button" class="button" @click="loadIndex()">重试读取状态</button>
      <button v-else-if="!processing && index" ref="indexControl" type="button" class="button" :disabled="syncingIndex || Boolean(activity)" @click="loadIndex('POST')">
        <RefreshCw :size="14" /> {{ indexed ? '重建索引' : '建立索引' }}
      </button>
      <button v-if="!processing && settings?.ocr_language && !ocrOverLimit" ref="ocrControl" type="button" class="button"
        :disabled="syncingIndex || Boolean(activity)" @click="loadIndex('POST', true)">
        <ScanText :size="14" /> OCR 识别扫描页
      </button>
      <p v-if="settings?.ocr_language" class="muted">
        {{ ocrNames[settings.ocr_language] }} · 最多 {{ settings.ocr_max_pages }} 页<span v-if="index?.method === 'ocr'"> · 已用 OCR 建立索引</span>
      </p>
      <p v-if="settings?.ocr_language && ocrOverLimit" class="muted">
        这份 PDF 有 {{ pages }} 页，超出 OCR 页数限制。请先
        <RouterLink class="text-link" :to="{ name: 'tools', query: { op: 'split', document: id } }">拆分 PDF</RouterLink>
        并导入需要识别的产物。
      </p>
    </section>

    <form v-if="indexed" class="assistant-form" @submit.prevent="execute('question', true)">
      <label class="field">检索范围<select v-model="scope" aria-label="检索范围"><option value="all">整份文档</option><option value="page">当前页（第 {{ page }} 页）</option></select></label>
      <label class="field">问题或关键词<textarea ref="questionControl" v-model="question" rows="3" maxlength="1000" placeholder="例如：文档使用了什么研究方法？" /></label>
      <button class="button" :disabled="!question.trim() || Boolean(activity)"><FileSearch :size="15" /> {{ activity === 'search' ? '正在查找…' : '查找原文' }}</button>

      <p v-if="configError" class="error" role="alert">{{ configError }} <button type="button" class="text-link" @click="loadConfig">重试</button></p>
      <p v-else-if="config && !config.available" class="assistant-config muted">AI 问答和总结需要在后端配置模型服务。原文检索可直接使用。</p>
      <template v-else-if="config?.destination">
        <label class="consent">
          <input ref="consentControl" v-model="consent" type="checkbox" />
          <span>允许将本轮问题和选中的原文片段发送到 <strong>{{ config.destination }}</strong>。继续提问时也发送同一范围内最近两轮问答。</span>
        </label>
        <div class="assistant-buttons">
          <button class="button primary" type="button" :disabled="!consent || !question.trim() || Boolean(activity)" @click="execute('question')"><Send :size="14" /> 向 AI 提问</button>
          <button class="button" type="button" :disabled="!consent || Boolean(activity)" @click="execute('summary')">总结</button>
        </div>
        <div v-if="selectedAction" class="selection-prompt">
          <div class="section-head"><strong>第 {{ selectedAction.page }} 页选区</strong><button type="button" class="text-link" @click="selectedAction = undefined">清除选区</button></div>
          <blockquote>{{ selectedAction.text }}</blockquote>
          <label v-if="selectedAction.action === 'translate'" class="field">翻译目标语言
            <select v-model="targetLanguage" aria-label="翻译目标语言"><option>中文</option><option>English</option></select>
          </label>
          <button class="button primary" type="button" :disabled="!consent || Boolean(activity)" @click="execute(selectedAction.action)">
            {{ selectedAction.action === 'explain' ? '解释选区' : '翻译选区' }}
          </button>
        </div>
      </template>
    </form>

    <section v-if="resultTitle" class="assistant-result" aria-label="文档助手结果">
      <div class="section-head"><h3>{{ resultTitle }}</h3><span class="status">{{ resultScope }}</span></div>
      <p v-if="resultQuestion && resultTitle === 'AI 回答'" class="muted">{{ resultQuestion }}</p>
      <button v-if="savedId" type="button" class="button" :disabled="savingNote || Boolean(activity)" @click="saveNote"><NotebookPen :size="15" /> 保存为笔记</button>
      <p v-if="coverage && coverage.sent_chunks < coverage.total_chunks && resultTitle === '文档总结'" class="muted">
        总结抽取了 {{ coverage.sent_chunks }} 个片段，所选范围共 {{ coverage.total_chunks }} 个。
      </p>
      <div v-if="activity === 'analysis'" class="assistant-progress">
        <span role="status">{{ output.length ? '正在生成…' : '正在连接模型…' }}</span>
        <button class="button" type="button" @click="stop"><Square :size="13" /> 停止</button>
      </div>
      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <p v-if="notice" role="status" class="muted">{{ notice }}</p>
      <div v-if="output.length" class="assistant-answer markdown-body" v-html="answerHtml" @click="citationClick"></div>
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

  </aside>
</template>
