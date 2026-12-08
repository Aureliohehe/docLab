import { ref, watch } from 'vue'

export const dark = ref(localStorage.getItem('doclab-theme') === 'dark')

watch(dark, (value) => {
  const theme = value ? 'dark' : 'light'
  document.documentElement.dataset.theme = theme
  localStorage.setItem('doclab-theme', theme)
}, { immediate: true })
