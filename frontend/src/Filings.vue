<script setup>
import { onMounted, ref } from 'vue'
import { backendLink, request, transcriptPath } from './api'

const filings = ref([])
const loading = ref(true)
const error = ref('')

onMounted(async () => {
  try {
    filings.value = (await request('/api/transcripts')).transcripts
  } catch (failure) {
    error.value = failure.message
  } finally {
    loading.value = false
  }
})
</script>

<template>
  <section class="mb-9 max-w-2xl">
    <h1 class="text-4xl font-semibold tracking-tight sm:text-6xl">Earnings call filings</h1>
    <p class="mt-4 text-muted">Browse transcripts and generate summaries of management commentary, guidance, and analyst Q&amp;A.</p>
  </section>
  <p v-if="loading" role="status">Loading filings…</p>
  <p v-else-if="error" role="alert">{{ error }}</p>
  <p v-else-if="!filings.length" role="status">No filings available yet.</p>
  <ul v-else class="divide-y divide-line overflow-hidden rounded-xl border border-line bg-panel">
    <li v-for="filing in filings" :key="filing.id" class="flex flex-wrap items-center justify-between gap-4 px-5 py-5 sm:px-7">
      <div class="min-w-0">
        <p class="mb-1 text-xs font-semibold tracking-wider text-accent">{{ filing.symbol }}</p>
        <RouterLink :to="'/transcripts/' + filing.id" class="text-lg font-semibold hover:underline">{{ filing.company }}</RouterLink>
        <p class="mt-1 text-sm text-muted">{{ [filing.quarter, filing.source].filter(Boolean).join(' · ') }}</p>
      </div>
      <div class="flex flex-wrap items-center gap-4 text-sm">
        <RouterLink :to="'/transcripts/' + filing.id" class="button">Summary</RouterLink>
        <a :href="backendLink(transcriptPath(filing.id, 'text'))" target="_blank" rel="noopener noreferrer" class="nav-link">Text ↗</a>
      </div>
    </li>
  </ul>
</template>
