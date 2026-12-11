<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ArrowRight, ArrowUpRight, Copy, Download, FileText, Image } from 'lucide-vue-next'
import { artifactUrl, message, sizeLabel } from '../api'
import type { ProcessingTask } from '../api'
import { MAX_FILE_BYTES } from '../toolPages'
import DocumentCover from './DocumentCover.vue'

type Artifact = ProcessingTask['artifacts'][number]
const props = defineProps<{ files: Artifact[]; importing?: boolean; embedded?: boolean }>()
const emit = defineEmits<{ continue: [file: Artifact] }>()
const selected = ref('')
const preview = ref('')
const rendered = ref('')
const loading = ref(false)
const error = ref('')
const copyMessage = ref('')
const copyError = ref('')
const retry = ref(0)
const previewLimit = 256 * 1024
const file = computed(() => props.files.find((item) => item.id === selected.value) ?? props.files[0])
const kind = computed(() => file.value?.name.split('.').at(-1)?.toLowerCase())

watch([() => file.value?.id, retry], async ([id], _, cleanup) => {
  preview.value = ''
  rendered.value = ''
  error.value = ''
  copyMessage.value = ''
  copyError.value = ''
  loading.value = false
  const item = file.value
  if (!id || !item || !/\.(txt|md)$/i.test(item.name)) return
  const controller = new AbortController()
  cleanup(() => controller.abort())
  loading.value = true
  try {
    const response = await fetch(artifactUrl(id, false), {
      signal: controller.signal, headers: { Range: 'bytes=0-' + (previewLimit - 1) },
    })
    if (!response.ok || item.size > previewLimit && response.status !== 206) {
      await response.body?.cancel()
      throw new Error('无法预览此产物，请重试或下载。')
    }
    const value = await response.text()
    if (controller.signal.aborted) return
    preview.value = value
    if (item.name.endsWith('.md')) {
      const { noteMarkdown } = await import('../markdown')
      if (!controller.signal.aborted) rendered.value = noteMarkdown.render(value)
    }
  } catch (cause) {
    if (!controller.signal.aborted) error.value = message(cause)
  } finally {
    if (!controller.signal.aborted) loading.value = false
  }
}, { immediate: true })

async function copyPreview() {
  copyMessage.value = ''
  copyError.value = ''
  try {
    await navigator.clipboard.writeText(preview.value)
    copyMessage.value = file.value && file.value.size > previewLimit ? '已复制预览内容。' : '已复制。'
  } catch { copyError.value = '无法访问剪贴板，可选择原文手动复制。' }
}
</script>

<template>
  <section class="tool-results-panel" :class="embedded ? 'tool-results-embedded' : 'card'" aria-labelledby="tool-results-heading">
    <h2 id="tool-results-heading">处理结果</h2>
    <ul class="tool-artifact-list">
      <li v-for="item in files" :key="item.id" :class="{ 'tool-artifact-selected': file?.id === item.id }">
        <button type="button" class="tool-artifact-select" :aria-pressed="file?.id === item.id" @click="selected = item.id">
          <Image v-if="item.name.endsWith('.png')" :size="18" /><FileText v-else :size="18" />
          <span><strong>{{ item.name }}</strong><small>{{ sizeLabel(item.size) }}</small></span>
        </button>
        <a class="icon-btn" :href="artifactUrl(item.id)" download :aria-label="'下载 ' + item.name" title="下载"><Download :size="17" /></a>
      </li>
    </ul>
    <template v-if="file">
      <div v-if="kind === 'pdf'" class="tool-result-pdf">
        <figure v-if="!embedded" class="tool-result-paper">
          <DocumentCover :id="file.id" artifact />
          <figcaption>第 1 页 · {{ file.name }}</figcaption>
        </figure>
        <div class="tool-result-actions">
          <a class="button" :href="artifactUrl(file.id, false)" target="_blank" rel="noopener">打开文档 <ArrowUpRight :size="15" /></a>
          <button v-if="!embedded" type="button" class="button primary" :disabled="importing || file.size > MAX_FILE_BYTES"
            @click="emit('continue', file)">{{ importing ? '正在导入…' : '继续处理' }} <ArrowRight :size="15" /></button>
          <template v-if="!embedded">
            <p v-if="file.size > MAX_FILE_BYTES" class="muted">超过 40 MB 的产物可打开和下载。继续处理需要先减小文件。</p>
            <p v-else class="muted">继续处理会将这份 PDF 导入资料库。</p>
          </template>
        </div>
      </div>
      <div v-else class="tool-result-preview">
        <img v-if="kind === 'png'" :key="file.id" :src="artifactUrl(file.id, false)" :alt="file.name + ' 预览'"
          @error="error = '无法显示图片预览，请下载查看。'" />
        <p v-if="error" class="error" role="alert">{{ error }} <button v-if="kind !== 'png'" type="button" class="text-link" @click="retry++">重试</button></p>
        <p v-else-if="loading" class="muted" role="status">正在读取产物…</p>
        <template v-else-if="kind === 'txt' || kind === 'md'">
          <div v-if="preview" class="tool-preview-actions">
            <button type="button" class="button" @click="copyPreview"><Copy :size="14" /> {{ file.size > previewLimit ? '复制预览' : '复制文本' }}</button>
            <span v-if="copyMessage" class="muted" role="status">{{ copyMessage }}</span>
            <span v-if="copyError" class="error" role="alert">{{ copyError }}</span>
          </div>
          <p v-if="file.size > previewLimit" class="muted">预览前 256 KB，下载可查看完整内容。</p>
          <div class="tool-conversion-preview" :class="{ 'tool-preview-columns': kind === 'md' }">
            <section class="tool-output-pane" :aria-label="kind === 'md' ? 'Markdown 源文' : '纯文本预览'">
              <h3>{{ kind === 'md' ? 'Markdown 源文' : '纯文本预览' }}</h3><pre tabindex="0">{{ preview || '文件没有文本内容。' }}</pre>
            </section>
            <section v-if="kind === 'md'" class="tool-output-pane" aria-label="Markdown 预览">
              <h3>渲染预览</h3><div class="markdown-body" tabindex="0" v-html="rendered"></div>
            </section>
          </div>
        </template>
      </div>
    </template>
  </section>
</template>
