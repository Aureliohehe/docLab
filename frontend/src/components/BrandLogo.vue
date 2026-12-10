<script setup lang="ts">
withDefaults(defineProps<{ symbol?: boolean; monochrome?: boolean }>(), {
  symbol: false,
  monochrome: false,
})
const mark = import.meta.env.BASE_URL + 'noema.svg'
</script>

<template>
  <span class="brand-logo" :class="{ 'brand-monochrome': monochrome }" translate="no">
    <span class="brand-symbol" aria-hidden="true">
      <img :src="mark" width="34" height="34" alt="" />
    </span>
    <span v-if="!symbol" class="brand-wordmark">Noema<span aria-hidden="true">.</span></span>
  </span>
</template>
