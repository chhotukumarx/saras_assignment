<script setup>
import { inject, onMounted, ref, watch } from 'vue'
import { backendLink, request, transcriptPath } from './api'

const props = defineProps({ id: { type: String, required: true } })
const update = inject('filingUpdate')
const filing = ref(null)
const summary = ref(null)
const loading = ref(true)
const working = ref(false)
const error = ref('')
const summaryPath = transcriptPath(props.id, 'summary')
const sections = {
  tldr: 'TL;DR',
  management_commentary: 'Management commentary',
  guidance_outlook: 'Guidance and outlook',
  segment_performance: 'Segment performance',
  risks: 'Risks',
}

let loadVersion = 0

async function load() {
  const version = ++loadVersion
  error.value = ''
  try {
    const data = await request('/api/transcripts')
    if (version !== loadVersion) return
    filing.value = data.transcripts.find((item) => item.id === props.id)
    if (!filing.value) throw new Error('Transcript not found.')
    try {
      const saved = await request(summaryPath)
      if (version === loadVersion) summary.value = saved
    } catch (failure) {
      if (failure.status !== 404) throw failure
      if (version === loadVersion) summary.value = null
    }
  } catch (failure) {
    if (version === loadVersion) error.value = failure.message
  } finally {
    if (version === loadVersion) loading.value = false
  }
}

onMounted(load)
watch(update, (event) => {
  if (event.type === 'snapshot' || (event.type === 'transcript.new' && event.data.id === props.id)) {
    load()
  } else if (event.type === 'summary.ready' && event.data.transcript_id === props.id) {
    load()
  }
})

// async function generate() {
//   error.value = ''
//   working.value = true
//   try {
//     await request(transcriptPath(props.id, 'extract'), { method: 'POST' })
//     summary.value = await request(summaryPath, { method: 'POST' })
//   } catch (failure) {
//     error.value = failure.message
//   } finally {
//     working.value = false
//   }
// }
</script>

<template>
  <RouterLink to="/" class="nav-link text-sm"><span class="border border-slate-200 px-1">←</span> filings</RouterLink>
  <p v-if="loading" class="mt-6" role="status">Loading summary…</p>
  <section v-if="filing" class="mt-5">
    <p class="text-sm font-semibold tracking-wider text-accent">{{ [filing.symbol, filing.quarter].filter(Boolean).join(' · ') }}</p>
    <h1 class="mt-2 text-4xl font-semibold tracking-tight">{{ filing.company }}</h1>

    <p v-if="!loading && !summary && !working" class="mt-4 text-sm text-muted">Waiting for the automatic summary. <span >AI Summary Work in progress.. it will auto update</span></p>
    <div class="mt-5 flex flex-wrap items-center gap-4 text-sm">
      <!-- <button v-if="!summary" type="button" class="button" :disabled="loading || working" @click="generate">
        {{ working ? 'Generating…' : 'Generate summary' }}
      </button> -->
      
      <a :href="backendLink(transcriptPath(id, 'text'))" target="_blank" rel="noopener noreferrer" class="nav-link">Transcript text ↗</a>

      <a v-if="summary" :href="backendLink(summaryPath)" target="_blank" rel="noopener noreferrer" class="nav-link">Summary JSON ↗</a>

    </div>
<br>
    <p class="animate-pulse font-slate-300 text-sm">Auto-update summary with latest concall transcript
      
    </p>

  </section>
  <p v-if="error" class="mt-5 text-red-300" role="alert">{{ error }}</p>
  <article v-if="summary" class="mt-8 divide-y divide-line rounded-xl border border-line bg-panel">
    <section v-for="(title, key) in sections" :key="key" class="px-6 py-5">
      <h2 class="mb-2 font-semibold">{{ title }}</h2>
      <ul v-if="summary[key].length" class="list-disc space-y-1 ps-5 text-muted">
        <li v-for="(item, index) in summary[key]" :key="index">{{ item }}</li>
      </ul>
      <p v-else class="text-muted">No items reported.</p>
    </section>
    <section class="px-6 py-5">
      <h2 class="mb-2 font-semibold">Key metrics</h2>
      <ul v-if="summary.key_metrics.length" class="list-disc space-y-1 ps-5 text-muted">
        <li v-for="(metric, index) in summary.key_metrics" :key="index">
          <strong>{{ metric.name }}</strong> · {{ [metric.value, metric.period, metric.speaker].filter(Boolean).join(' · ') }}
        </li>
      </ul>
      <p v-else class="text-muted">No items reported.</p>
    </section>
    <section class="space-y-3 px-6 py-5">
      <h2 class="font-semibold">Analyst Q&amp;A</h2>
      <div v-for="(item, index) in summary.analyst_qa" :key="index">
        <p class="font-medium">{{ item.analyst ? item.analyst + ' · ' : '' }}{{ item.question }}</p>
        <p class="text-muted">{{ item.answer }}</p>
      </div>
      <p v-if="!summary.analyst_qa.length" class="text-muted">No items reported.</p>
    </section>
  </article>
</template>
