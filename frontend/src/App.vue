<script setup>
import { onMounted, onUnmounted, provide, ref, shallowRef } from 'vue'
import { backendLink } from './api'
const update = shallowRef(null)
const connected = ref(false)
let socket
let reconnect
provide('filingUpdate', update)

function connect() {
  const url = new URL('/ws', window.location.href)
  url.protocol = url.protocol === 'https:' ? 'wss:' : 'ws:'
  socket = new WebSocket(url)
  socket.onopen = () => { connected.value = true }
  socket.onmessage = ({ data }) => { update.value = JSON.parse(data) }
  socket.onclose = () => {
    connected.value = false
    reconnect = window.setTimeout(connect, 3000)
  }
}

onMounted(connect)
onUnmounted(() => {
  window.clearTimeout(reconnect)
  socket.onclose = null
  socket.close()
})
</script>

<template>
  <header class="border-b border-line">
    <nav class="shell flex flex-wrap items-center gap-x-6 gap-y-2 py-4">
      <RouterLink to="/" class="mr-auto flex items-center gap-3 font-bold">
        
        AI Updates
      </RouterLink>
      <span class="text-xs text-muted" role="status">{{ connected ? 'Live updates' : 'Connecting…' }}<span class="animate-ping">0</span></span>
      <!-- <RouterLink to="/" class="nav-link">Filings</RouterLink> -->
      <RouterLink to="/samples" class="nav-link">Sample summaries</RouterLink>
      <a :href="backendLink('/docs')" target="_blank" rel="noopener noreferrer" class="nav-link">API docs</a>
    </nav>
  </header>
  <main class="shell py-10 sm:py-16">
    <RouterView :key="$route.path" />
  </main>
</template>
