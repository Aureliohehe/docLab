import '@fontsource-variable/dm-sans'
import './style.css'
import { createPinia } from 'pinia'
import { createApp } from 'vue'
import { createRouter, createWebHistory } from 'vue-router'
import App from './App.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'home', component: () => import('./views/Home.vue') },
    { path: '/research/:id?', name: 'research', component: () => import('./views/Research.vue') },
    { path: '/research/projects/:projectId', name: 'research-project', component: () => import('./views/Research.vue') },
    { path: '/library', name: 'library', component: () => import('./views/Library.vue') },
    { path: '/tools', name: 'tools', component: () => import('./views/Tools.vue') },
    { path: '/tasks', name: 'tasks', component: () => import('./views/Tasks.vue') },
    { path: '/notes', name: 'notes', component: () => import('./views/Notes.vue') },
    { path: '/settings', name: 'settings', component: () => import('./views/Settings.vue') },
    { path: '/reader/:id', name: 'reader', component: () => import('./views/Reader.vue') },
    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],
  scrollBehavior: (to, from) => to.name === 'tasks' && from.name === 'tasks' ? false : { top: 0 },
})

createApp(App).use(createPinia()).use(router).mount('#app')
