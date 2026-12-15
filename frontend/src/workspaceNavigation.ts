import { Activity, FolderOpen, House, NotebookPen, Settings, Telescope, Wrench } from 'lucide-vue-next'

export const workspaceNavigation = [
  { name: 'home', path: '/', label: '首页', icon: House },
  { name: 'library', path: '/library', label: '资料库', icon: FolderOpen },
  { name: 'research', path: '/research', label: '研究', icon: Telescope },
  { name: 'notes', path: '/notes', label: '笔记', icon: NotebookPen },
  { name: 'tools', path: '/tools', label: '工具', icon: Wrench },
  { name: 'tasks', path: '/tasks', label: '活动', icon: Activity },
  { name: 'settings', path: '/settings', label: '偏好设置', icon: Settings },
]
