<script setup lang="ts">
import { computed, ref } from 'vue'
import { NModal } from 'naive-ui'
import { Search, X } from 'lucide-vue-next'
import { sizeLabel } from '../api'
import { useWorkspace } from '../store'

const props = defineProps<{ exclude: string[]; multiple: boolean; limit: number }>()
const emit = defineEmits<{ close: []; add: [ids: string[]] }>()
const store = useWorkspace()
const search = ref('')
const selection = ref<string[]>([])
const candidates = computed(() => {
  const query = search.value.trim().toLocaleLowerCase()
  return store.documents.filter((doc) => !props.exclude.includes(doc.id) &&
    (!query || [doc.name, ...doc.tags].some((value) => value.toLocaleLowerCase().includes(query))))
})

function toggle(id: string, checked: boolean) {
  if (!props.multiple) selection.value = [id]
  else if (!checked) selection.value = selection.value.filter((item) => item !== id)
  else if (selection.value.length < props.limit) selection.value = [...selection.value, id]
}
</script>

<template>
  <NModal :show="true" @update:show="!$event && emit('close')">
    <div class="modal card tool-picker" role="dialog" aria-modal="true" aria-labelledby="tool-picker-title">
      <div class="section-head"><h2 id="tool-picker-title">从资料库添加</h2><button type="button" class="icon-btn" aria-label="关闭文件选择" @click="emit('close')"><X :size="19" /></button></div>
      <label class="input-icon"><Search :size="16" /><input v-model="search" type="search" placeholder="搜索文件名或标签" aria-label="搜索资料库文件" /></label>
      <div v-if="candidates.length" class="tool-picker-list">
        <label v-for="doc in candidates" :key="doc.id" class="tool-picker-row" :class="{ 'tool-picker-selected': selection.includes(doc.id) }">
          <input :type="multiple ? 'checkbox' : 'radio'" name="tool-files" :checked="selection.includes(doc.id)"
            :disabled="multiple && selection.length >= limit && !selection.includes(doc.id)"
            :aria-label="'选择 ' + doc.name" @change="toggle(doc.id, ($event.target as HTMLInputElement).checked)" />
          <span><strong :title="doc.name">{{ doc.name }}</strong><small>{{ doc.pages }} 页 · {{ sizeLabel(doc.size) }}</small></span>
        </label>
      </div>
      <p v-else class="tool-picker-empty muted">{{ search.trim() ? '没有匹配的 PDF。' : store.documents.length ? '没有更多可添加的 PDF。' : '资料库还没有 PDF，可从本地导入。' }}</p>
      <div class="dialog-actions">
        <span class="muted" role="status">{{ selection.length ? '已选 ' + selection.length + ' 份' : '' }}</span>
        <button class="button" type="button" @click="emit('close')">取消</button>
        <button class="button primary" type="button" :disabled="!selection.length" @click="emit('add', selection)">添加所选文件</button>
      </div>
    </div>
  </NModal>
</template>
