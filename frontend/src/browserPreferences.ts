import { ref, watch } from 'vue'

export const preferenceSaveError = ref('')
const unsavedKeys = new Set<string>()

export function browserPreference<T extends string>(key: string, allowed: readonly T[], fallback: T) {
  let initial = fallback
  try {
    const stored = localStorage.getItem(key)
    initial = allowed.find((value) => value === stored) ?? fallback
  } catch { /* The workspace can use defaults without browser storage. */ }

  const preference = ref<T>(initial)
  watch(preference, (value) => {
    try {
      localStorage.setItem(key, value)
      unsavedKeys.delete(key)
    } catch {
      unsavedKeys.add(key)
    }
    preferenceSaveError.value = unsavedKeys.size ? '当前更改已生效，浏览器未能保存部分偏好。' : ''
  }, { flush: 'sync' })
  return preference
}

export const density = browserPreference('doclab-density', ['standard', 'compact'], 'standard')
export const resumeReading = browserPreference('doclab-resume-reading', ['on', 'off'], 'on')
export const readerZoom = browserPreference('doclab-reader-zoom', ['fit', '100', '125'], 'fit')
