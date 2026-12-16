<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { ArrowRight, ChevronDown } from 'lucide-vue-next'
import { api, json, message } from '../api'
import type { ResearchBudget, ResearchPlan, ResearchRun, ResearchScope } from '../research'

const emit = defineEmits<{ created: [run: ResearchRun] }>()
const form = reactive<ResearchScope>({
  field: '', goal: '', focus: '', year_from: null, year_to: null, depth: 'standard', paper_limit: 16,
  request_limit: null, download_policy: 'metadata', download_limit: 5, download_mb: 48, index: false, queries: [],
})
const queryText = ref('')
const generated = ref('')
const preview = ref<(ResearchPlan & { budgets: ResearchBudget })>()
const pending = ref<'plan' | 'start'>()
const error = ref('')
let revision = 0
const automatic = computed(() => form.download_policy === 'open_access')
const requestBudget = computed(() => {
  const depthLimit = { quick: 14, standard: 24, deep: 36 }[form.depth]
  return Math.min(form.request_limit || depthLimit, depthLimit)
})

function editedScope() {
  editedQueries()
  if (queryText.value === generated.value) queryText.value = ''
  generated.value = ''
}

function editedQueries() {
  revision++
  preview.value = undefined
}

function revealInvalid(event: Event) {
  const target = event.target
  if (!(target instanceof HTMLElement)) return
  const settings = target.closest('details')
  if (settings) settings.open = true
}

function requestScope() {
  const queries = [...new Set(queryText.value.split('\n').map((value) => value.trim()).filter(Boolean))]
  if (queries.length > 6 || queries.some((value) => value.length > 200)) {
    throw new Error('检索词最多 6 条，每条最多 200 个字符。')
  }
  if (form.year_from && form.year_to && form.year_from > form.year_to) {
    throw new Error('起始年份应早于或等于结束年份。')
  }
  return { ...form, year_from: form.year_from || null, year_to: form.year_to || null,
    request_limit: form.request_limit || null, queries }
}

async function submit(action: 'plan' | 'start') {
  if (pending.value || !form.field.trim()) return
  pending.value = action
  error.value = ''
  try {
    const submittedRevision = revision
    const scope = requestScope()
    if (action === 'plan') {
      const result = await api<ResearchPlan & { budgets: ResearchBudget }>('/research/plan', json('POST', scope))
      if (submittedRevision !== revision) return
      preview.value = result
      if (!queryText.value.trim()) generated.value = queryText.value = preview.value.queries.join('\n')
    } else {
      const run = await api<ResearchRun>('/research', json('POST', { ...scope, consent: true }))
      emit('created', run)
    }
  } catch (cause) {
    error.value = message(cause)
  } finally {
    pending.value = undefined
  }
}
</script>

<template>
  <form class="research-form" aria-labelledby="research-setup" @invalid.capture="revealInvalid" @submit.prevent="submit('start')">
    <h2 id="research-setup">新建调研</h2>
    <label class="field research-topic">研究领域
      <input v-model="form.field" required maxlength="200" placeholder="例如 KV Cache Management" @input="editedScope" />
    </label>

    <fieldset class="research-download-choice" @change="editedScope">
      <legend>全文获取</legend>
      <label class="research-check"><input v-model="form.download_policy" type="radio" name="download-policy" value="metadata" /> 仅收集论文题录</label>
      <label class="research-check"><input v-model="form.download_policy" type="radio" name="download-policy" value="open_access" /> 自动获取开放 PDF 并导入资料库</label>
    </fieldset>

    <details class="research-disclosure research-advanced">
      <summary><ChevronDown :size="16" aria-hidden="true" /> <span>范围与资源设置</span></summary>
      <div class="research-form-fields" @input="editedScope" @change="editedScope">
        <label class="field research-wide">研究目标<input v-model="form.goal" maxlength="500" placeholder="例如 梳理主要技术路线" /></label>
        <label class="field research-wide">研究重点<input v-model="form.focus" maxlength="300" placeholder="多个重点用顿号分隔" /></label>
        <label class="field">起始年份<input v-model="form.year_from" type="number" min="1500" max="2100" placeholder="不限" /></label>
        <label class="field">结束年份<input v-model="form.year_to" type="number" min="1500" max="2100" placeholder="不限" /></label>
        <label class="field">调研深度<select v-model="form.depth"><option value="quick">快速</option><option value="standard">标准</option><option value="deep">深入</option></select></label>
        <label class="field">入选论文数上限<input v-model="form.paper_limit" required type="number" min="3" max="36" /></label>
        <label class="field">学术请求上限<input v-model="form.request_limit" type="number" min="4" max="36" placeholder="按调研深度设置" /></label>
        <template v-if="automatic">
          <label class="field">尝试获取的篇数上限<input v-model="form.download_limit" required type="number" min="0" max="12" /></label>
          <label class="field">下载总量上限（MB）<input v-model="form.download_mb" required type="number" min="4" max="128" /></label>
          <label class="research-check research-wide"><input v-model="form.index" type="checkbox" /> 为已关联的 PDF 建立本地文本索引</label>
        </template>
      </div>

      <div class="research-query">
        <label class="field">自定义检索词
          <textarea v-model="queryText" rows="3" maxlength="1205" placeholder="每行一条，留空时自动生成" @input="editedQueries" />
        </label>
        <div class="research-actions">
          <button type="button" class="button" :disabled="Boolean(pending) || !form.field.trim()" @click="submit('plan')">
            {{ pending === 'plan' ? '正在生成…' : '生成并预览检索词' }}
          </button>
          <span v-if="preview" class="muted research-caption" role="status">
            {{ preview.budgets.requests }} 次请求上限 · {{ preview.budgets.candidates }} 条候选上限 · {{ preview.budgets.seconds }} 秒
          </span>
        </div>
        <p v-if="preview?.concepts.length" class="muted research-caption">核心概念 · {{ preview.concepts.join('、') }}</p>
      </div>
    </details>

    <p class="research-consent muted" id="research-consent">
      开始即授权将检索词和年份发送给 OpenAlex、Crossref 和 arXiv。最多 {{ requestBudget }} 次学术请求。<template v-if="automatic">本次最多尝试获取 {{ form.download_limit }} 篇开放 PDF，累计 {{ form.download_mb }} MB。</template>
    </p>
    <p v-if="error" class="error" role="alert">{{ error }}</p>
    <div class="research-actions">
      <button class="button primary" :disabled="Boolean(pending) || !form.field.trim()" aria-describedby="research-consent">
        {{ pending === 'start' ? '正在提交…' : '授权并开始调研' }} <ArrowRight :size="15" aria-hidden="true" />
      </button>
    </div>
  </form>
</template>
