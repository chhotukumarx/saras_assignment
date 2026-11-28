<script setup>
import { backendLink } from './api'
</script>

<template>
  <header class="border-b border-line">
    <nav class="shell flex flex-wrap items-center gap-x-6 gap-y-2 py-4">
      <RouterLink to="/" class="mr-auto flex items-center gap-3 font-bold">
        <span class="grid size-8 place-items-center rounded-lg bg-accent text-sm text-ink" aria-hidden="true">↗</span>
        Earnings Watch
      </RouterLink>
      <RouterLink to="/" class="nav-link">Filings</RouterLink>
      <a :href="backendLink('/docs')" target="_blank" rel="noopener noreferrer" class="nav-link">API docs ↗</a>
    </nav>
  </header>
  <main class="shell py-10 sm:py-16">
    <RouterView :key="$route.path" />
  </main>
</template>
