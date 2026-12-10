import { computed, ref, watch } from 'vue'
import { browserPreference, density } from './browserPreferences'

export const theme = browserPreference('doclab-theme', ['light', 'dark', 'system'], 'system')
const system = window.matchMedia('(prefers-color-scheme: dark)')
const systemDark = ref(system.matches)
system.addEventListener('change', (event) => { systemDark.value = event.matches })

export const dark = computed(() => theme.value === 'system' ? systemDark.value : theme.value === 'dark')

export function toggleTheme() {
  theme.value = dark.value ? 'light' : 'dark'
}

watch(dark, (value) => {
  document.documentElement.dataset.theme = value ? 'dark' : 'light'
  document.querySelector('meta[name="theme-color"]')?.setAttribute(
    'content', getComputedStyle(document.documentElement).getPropertyValue('--surface').trim(),
  )
}, { immediate: true, flush: 'sync' })

watch(density, (value) => {
  document.documentElement.dataset.density = value
}, { immediate: true, flush: 'sync' })
