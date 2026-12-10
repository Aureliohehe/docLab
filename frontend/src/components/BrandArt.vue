<script setup lang="ts">
import { computed } from 'vue'
import { brandAsset } from '../brand'
import type { BrandIllustration } from '../brand'

const props = defineProps<{ kind: BrandIllustration }>()
const src = computed(() => brandAsset(props.kind))
</script>

<template>
  <img v-if="src" class="brand-art" :src="src" width="192" height="192" alt="" decoding="async" />
  <slot v-else />
</template>
