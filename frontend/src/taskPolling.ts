import { onMounted, onUnmounted, ref } from 'vue'
import { message } from './api'
import { useWorkspace } from './store'

export function useTaskPolling(shouldRefresh = () => true, refresh?: () => Promise<void>, delay = () => 1200) {
  const store = useWorkspace()
  const error = ref('')
  let timer: ReturnType<typeof setTimeout>
  let stopped = false

  async function poll() {
    if (stopped) return
    if (shouldRefresh()) {
      try {
        await (refresh ?? store.refreshTasks)()
        error.value = ''
      } catch (cause) {
        error.value = message(cause)
      }
    }
    if (!stopped) timer = setTimeout(poll, delay())
  }

  onMounted(poll)
  onUnmounted(() => { stopped = true; clearTimeout(timer) })
  return error
}
