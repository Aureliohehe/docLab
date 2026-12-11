<script setup lang="ts">
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import { ArrowRight, History } from 'lucide-vue-next'
import type { Operation } from '../api'
import { conversions, operations, pageOperations, tools } from '../tools'
import ToolWorkspace from '../components/ToolWorkspace.vue'
import BrandArt from '../components/BrandArt.vue'
import type { BrandIllustration } from '../brand'
import '../toolWorkspace.css'

const route = useRoute()
const operation = computed(() => operations.find((item) => item === route.query.op))
const toolArt: Record<Operation, BrandIllustration> = {
  merge: 'merge', split: 'split', rotate: 'rotate', extract: 'extract',
  text: 'index', markdown: 'convert', png: 'scan',
}
const groups = [
  { name: '页面管理', items: pageOperations },
  { name: '格式转换', items: conversions },
]
const workspaceKey = computed(() => JSON.stringify([operation.value, route.query.document, route.query.task]))

function toolLink(op: Operation) {
  return { name: 'tools', query: { op } }
}
</script>

<template>
  <ToolWorkspace v-if="operation" :key="workspaceKey" :operation="operation" />
  <div v-else class="page tool-center">
    <div class="page-head tool-page-head">
      <div><h1>工具</h1><p>编辑页面、整理文档和转换 PDF 格式。</p></div>
      <RouterLink class="button" :to="{ name: 'tasks' }"><History :size="16" /> 活动</RouterLink>
    </div>
    <section v-for="group in groups" :key="group.name" class="tool-collection" :aria-label="group.name">
      <h2>{{ group.name }}</h2>
      <div class="tool-card-grid">
        <RouterLink v-for="op in group.items" :key="op" class="tool-card" :to="toolLink(op)">
          <div class="tool-card-copy"><h3>{{ tools[op].name }}</h3><p>{{ tools[op].description }}</p></div>
          <span class="tool-illustration"><BrandArt :kind="toolArt[op]"><component :is="tools[op].icon" :size="24" /></BrandArt></span>
          <ArrowRight class="tool-card-arrow" :size="15" aria-hidden="true" />
        </RouterLink>
      </div>
    </section>
  </div>
</template>
