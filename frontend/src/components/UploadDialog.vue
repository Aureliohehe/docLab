<script setup lang="ts">
import { ref, watch } from 'vue'
import { NModal, NProgress, useMessage } from 'naive-ui'
import { FileUp, X } from 'lucide-vue-next'
import { message, uploadDocument } from '../api'
import type { DocumentRecord } from '../api'
import { useWorkspace } from '../store'

const open = defineModel<boolean>('open', { required: true })
const emit = defineEmits<{ uploaded: [document: DocumentRecord] }>()
const store = useWorkspace()
const notify = useMessage()
const busy = ref(false)
const progress = ref(0)
const fileName = ref('')
const error = ref('')
const dragging = ref(false)
const input = ref<HTMLInputElement>()

watch(open, (value) => {
  if (value) {
    progress.value = 0
    error.value = ''
    fileName.value = ''
  }
})

async function submit(file?: File) {
  if (!file || busy.value) return
  fileName.value = file.name
  error.value = ''
  if (!/\.pdf$/i.test(file.name) || file.size > 40 * 1024 ** 2) {
    error.value = '请选择不超过 40 MB 的 PDF。'
    return
  }
  busy.value = true
  progress.value = 0
  try {
    const document = await uploadDocument(file, (value) => { progress.value = value })
    try {
      await store.refreshLibrary()
      notify.success('文档已上传')
    } catch (cause) {
      notify.warning('文档已上传，刷新后可查看。' + message(cause))
    }
    open.value = false
    emit('uploaded', document)
  } catch (cause) {
    error.value = message(cause)
  } finally {
    busy.value = false
    if (input.value) input.value.value = ''
  }
}
defineExpose({ submit })
</script>

<template>
  <NModal v-model:show="open" :mask-closable="!busy" :close-on-esc="!busy" auto-focus>
    <section class="modal card" aria-labelledby="upload-title" role="dialog" aria-modal="true">
      <div class="section-head">
        <div><h2 id="upload-title">上传 PDF</h2><p>导入到你的本地资料库。</p></div>
        <button class="icon-btn" aria-label="关闭上传窗口" :disabled="busy" @click="open = false"><X :size="20" /></button>
      </div>
      <button class="upload-area" :class="{ dragging }" :disabled="busy" @click="input?.click()"
        @dragover.prevent="dragging = true" @dragleave="dragging = false"
        @drop.prevent="dragging = false; submit($event.dataTransfer?.files[0])">
        <FileUp :size="27" /><strong>{{ busy ? fileName : '选择或拖放 PDF' }}</strong><small>单份文件最大 40 MB、500 页</small>
      </button>
      <input ref="input" class="sr-only" data-testid="pdf-upload" type="file" accept=".pdf,application/pdf"
        tabindex="-1" aria-label="选择 PDF 文件" @change="submit(($event.target as HTMLInputElement).files?.[0])" />
      <div v-if="busy" class="upload-progress" aria-live="polite">
        <p>{{ progress === 100 ? '正在校验 PDF…' : `正在上传 ${progress}%` }}</p>
        <NProgress type="line" :percentage="progress" :show-indicator="false" />
      </div>
      <p v-if="error" class="error" role="alert">{{ error }}</p>
    </section>
  </NModal>
</template>
