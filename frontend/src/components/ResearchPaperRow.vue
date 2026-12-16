<script setup lang="ts">
import { computed, nextTick, ref } from 'vue'
import { ArrowUpRight, BookOpen, ChevronDown, Download, FileDown, Pencil } from 'lucide-vue-next'
import { fileUrl } from '../api'
import type { DocumentRecord } from '../api'
import { publicationLine, readingPriorities, readingStates } from '../research'
import type { PaperDraft, PaperEdits, ReadingState, ResearchPaper } from '../research'
import DocumentIndexStatus from './DocumentIndexStatus.vue'

const props = defineProps<{
  paper: ResearchPaper, runId?: string, projectId?: string, order: number, expanded: boolean,
  draft?: PaperDraft, pending: boolean, active: boolean, importing: boolean, downloadBusy: boolean,
  acquisitionError?: string, saveError?: string, documentIndex?: DocumentRecord['index'],
}>()
const emit = defineEmits<{
  expand: [value: boolean], edit: [value?: PaperDraft], acquire: [],
  save: [edits: PaperEdits | null], navigate: [action: 'read' | 'index'], reading: [value: ReadingState],
}>()
const editButton = ref<HTMLButtonElement>()
const categoryInput = ref<HTMLInputElement>()
const editError = ref('')
const evaluation = computed(() => ({ ...props.paper.evaluation, ...props.paper.overrides }))
const publication = computed(() => publicationLine(props.paper.work))
const tags = computed(() => {
  const key = (value: string) => value.trim().normalize('NFKC').toLowerCase()
  const seen = new Set([key(evaluation.value.category), key(evaluation.value.kind), key(evaluation.value.priority), ''])
  return evaluation.value.tags.map((tag) => tag.trim()).filter((tag) => {
    const normalized = key(tag)
    if (seen.has(normalized)) return false
    seen.add(normalized)
    return true
  })
})
const textStatus = computed(() => {
  if (props.paper.document_id) return { label: '已关联本地 PDF', tone: 'success' }
  if (props.importing) return { label: '正在获取全文', tone: 'pending' }
  if (props.acquisitionError || props.paper.acquisition.status === 'failed') return { label: '全文获取失败', tone: 'danger' }
  if (props.active && props.paper.acquisition.status === 'pending') return { label: '等待获取全文', tone: 'pending' }
  if (props.paper.can_download) return { label: '可获取开放全文', tone: 'neutral' }
  if (props.active && !props.paper.acquisition.status) return { label: '待核查全文', tone: 'pending' }
  return { label: '无可获取的开放全文', tone: 'neutral' }
})
const reader = computed(() => ({
  name: 'reader', params: { id: props.paper.document_id ?? undefined },
  query: props.projectId ? { researchProject: props.projectId } : { research: props.runId },
}))
const indexAction = computed(() => props.documentIndex !== undefined && props.documentIndex?.status !== 'queued'
  && props.documentIndex?.status !== 'running' && props.documentIndex?.status !== 'succeeded')
const scores = computed(() => {
  const value = props.paper.evaluation
  return [
    ['综合分', value.score], ['主题匹配', value.relevance], ['目标匹配', value.goal],
    ['候选集被引', value.inbound], ['引用影响', value.impact], ['方向代表性', value.representative],
    ['时效', value.recency], ['分类覆盖加分', value.coverage_bonus],
  ]
})

async function beginEdit() {
  editError.value = ''
  emit('edit', { category: evaluation.value.category, priority: evaluation.value.priority,
    position: props.paper.overrides.position ?? props.paper.position, tagsText: evaluation.value.tags.join('、') })
  await nextTick()
  categoryInput.value?.focus()
}

function save() {
  if (!props.draft) return
  const { category, priority, position, tagsText } = props.draft
  const tags = [...new Set(tagsText.split(/[,，、]/).map((value) => value.trim()).filter(Boolean))]
  if (!category.trim() || tags.length > 8 || tags.some((value) => value.length > 32)) {
    editError.value = '请填写主分类。最多 8 个标签，每个最多 32 个字符。'
    return
  }
  editError.value = ''
  emit('save', { category: category.trim(), priority, position, tags })
}

async function cancelEdit() {
  if (props.pending) return
  emit('edit')
  await nextTick()
  editButton.value?.focus()
}
</script>

<template>
  <li :id="'paper-' + paper.id" class="research-paper" :value="order">
    <span class="research-order" :aria-label="'阅读顺序 ' + order">{{ order }}</span>
    <div class="research-paper-main">
      <h3>
        <a :href="paper.work.url" target="_blank" rel="noopener noreferrer" title="打开学术页面（新标签页）">
          <span>{{ paper.work.title }}</span><ArrowUpRight :size="14" aria-hidden="true" />
        </a>
      </h3>
      <p v-if="publication" class="research-publication muted">{{ publication }}</p>
      <div class="research-paper-labels">
        <span class="research-category"><span class="sr-only">主分类：</span>{{ evaluation.category }}</span>
        <span class="research-kind"><span class="sr-only">论文类型：</span>{{ evaluation.kind }}</span>
        <ul v-if="tags.length" class="research-tags" aria-label="论文标签">
          <li v-for="tag in tags" :key="tag">{{ tag }}</li>
        </ul>
      </div>
      <div class="research-row-controls research-actions">
        <button type="button" class="research-link research-expand" :aria-expanded="expanded" :aria-controls="'evidence-' + paper.id" @click="emit('expand', !expanded)">
          <ChevronDown :size="14" aria-hidden="true" /> 摘要与评价依据
        </button>
        <button v-if="!active && !draft" ref="editButton" type="button" class="research-link" :disabled="pending" data-research-action="edit" @click="beginEdit">
          <Pencil :size="13" aria-hidden="true" /> 编辑分类与顺序
        </button>
      </div>
    </div>
    <div class="research-paper-side">
      <span class="research-priority" :data-priority="evaluation.priority">{{ evaluation.priority }}</span>
      <span class="research-file-state" :data-tone="textStatus.tone"><i aria-hidden="true"></i>{{ textStatus.label }}</span>
      <div v-if="paper.document_id" class="research-actions research-file-actions">
        <RouterLink class="research-link research-read" :to="reader" data-research-action="read" @click="emit('navigate', 'read')"><BookOpen :size="15" aria-hidden="true" /> 阅读 PDF</RouterLink>
        <a class="research-link" :href="fileUrl(paper.document_id, true)" download><Download :size="15" aria-hidden="true" /> 下载 PDF</a>
      </div>
      <button v-else-if="!active && paper.can_download" type="button" class="button research-import" data-research-action="acquire"
        :aria-disabled="downloadBusy || pending" @click="!downloadBusy && !pending && emit('acquire')">
        <FileDown :size="15" aria-hidden="true" /> {{ importing ? '正在获取…' : textStatus.tone === 'danger' ? '重试获取 PDF' : '获取并导入 PDF' }}
      </button>
      <div v-if="paper.document_id" class="research-actions research-index">
        <RouterLink v-if="indexAction" class="research-link" :to="{ ...reader, query: { ...reader.query, assistant: 'index' } }"
          data-research-action="index" @click="emit('navigate', 'index')">建立文本索引</RouterLink>
        <DocumentIndexStatus v-else :index="documentIndex" />
      </div>
      <select v-if="paper.reading_state" class="research-reading-state" :aria-label="'阅读状态 · ' + paper.work.title"
        :value="paper.reading_state" :disabled="pending"
        @change="emit('reading', ($event.target as HTMLSelectElement).value as ReadingState)">
        <option v-for="(label, value) in readingStates" :key="value" :value="value">{{ label }}</option>
      </select>
    </div>

    <p v-if="acquisitionError" class="research-row-detail error" role="alert">{{ acquisitionError }}</p>
    <p v-else-if="!paper.document_id && paper.acquisition.status === 'failed' && paper.acquisition.reason"
      class="research-row-detail muted research-caption">{{ paper.acquisition.reason }}</p>
    <div :id="'evidence-' + paper.id" class="research-row-detail research-evidence" :hidden="!expanded">
      <template v-if="expanded">
        <h4>摘要</h4>
        <p>{{ paper.work.abstract || '数据源未提供摘要。' }}</p>
        <h4>推荐依据</h4>
        <p>{{ paper.evaluation.reason }}</p>
        <dl class="research-scores">
          <div v-for="[label, value] in scores" :key="label"><dt>{{ label }}</dt><dd>{{ value }}</dd></div>
        </dl>
        <p class="muted research-caption">评价版本 {{ paper.evaluation.rule }}<template v-if="Object.keys(paper.overrides).length"> · 集合已手动调整</template></p>
        <p v-if="paper.acquisition.reason" class="research-caption muted">{{ paper.acquisition.reason }}</p>
        <p v-if="paper.acquisition.version" class="research-caption muted">全文版本 {{ paper.acquisition.version }}<template v-if="paper.acquisition.license"> · {{ paper.acquisition.license }}</template></p>
        <p v-if="paper.work.publication" class="research-caption muted">
          正式版本 · <a class="research-link" :href="paper.work.publication.url" target="_blank" rel="noopener noreferrer">{{ paper.work.publication.doi }}</a>
        </p>
        <h4 v-if="paper.work.records.length">学术来源</h4>
        <ul v-if="paper.work.records.length" class="research-source-list">
          <li v-for="record in paper.work.records" :key="record.source + record.id">
            <a :href="record.url" target="_blank" rel="noopener noreferrer">{{ record.source }} · {{ record.id }}</a>
          </li>
        </ul>
        <details v-if="paper.evaluation.alternate_records?.length" class="research-disclosure">
          <summary><ChevronDown :size="14" aria-hidden="true" /> 相关版本与同名记录</summary>
          <ul class="research-source-list">
            <li v-for="record in paper.evaluation.alternate_records" :key="record.source + record.id">
              <a :href="record.url" target="_blank" rel="noopener noreferrer">{{ record.source }} · {{ record.id }} · {{ record.version }}</a>
            </li>
          </ul>
        </details>
        <p v-if="paper.work.discoveries.length" class="muted research-caption">发现路径 · {{ paper.work.discoveries.join('；') }}</p>
      </template>
    </div>

    <form v-if="draft" class="research-row-detail research-edit" @submit.prevent="save" @keydown.esc.stop.prevent="cancelEdit">
      <div class="research-form-fields">
        <label class="field research-wide">主分类<input ref="categoryInput" v-model="draft.category" required maxlength="80" /></label>
        <label class="field">阅读优先级<select v-model="draft.priority"><option v-for="priority in readingPriorities" :key="priority">{{ priority }}</option></select></label>
        <label class="field">同优先级内的顺序<input v-model="draft.position" type="number" required min="1" :max="projectId ? 1000000 : 36" /></label>
        <label class="field research-wide">标签<input v-model="draft.tagsText" placeholder="用顿号分隔，最多 8 个" /></label>
      </div>
      <p v-if="editError || saveError" class="error" role="alert">{{ editError || saveError }}</p>
      <div class="research-actions">
        <button class="button primary" :disabled="pending">保存</button>
        <button v-if="Object.keys(paper.overrides).length" class="button" type="button" :disabled="pending" @click="emit('save', null)">恢复推荐</button>
        <button class="research-link" type="button" :disabled="pending" @click="cancelEdit">取消编辑</button>
      </div>
    </form>
  </li>
</template>
