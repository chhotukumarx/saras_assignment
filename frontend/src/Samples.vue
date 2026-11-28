<script setup>
import { computed, onMounted, ref } from 'vue'
import { request } from './api'

const samples = ref([])
const selectedId = ref('')
const loading = ref(true)
const error = ref('')

const selectedSample = computed(
  () => samples.value.find((sample) => sample.id === selectedId.value) || null,
)

const sections = [
  ['tldr', 'TL;DR'],
  ['management_commentary', 'Management commentary'],
  ['guidance_outlook', 'Guidance and outlook'],
  ['segment_performance', 'Segment performance'],
  ['risks', 'Risks'],
]

onMounted(async () => {
  try {
    samples.value = await request('/api/samples')
    selectedId.value = samples.value[0]?.id || ''
  } catch (failure) {
    error.value = failure.message
  } finally {
    loading.value = false
  }
})
</script>

<template>
  <section class="mb-8 max-w-3xl">
    <h1 class="text-4xl font-semibold tracking-tight">Sample AI summaries</h1>
    <p class="mt-3 text-muted">Browse saved Q2 FY27 summaries from three companies.</p>
  </section>

  <p v-if="loading" role="status">Loading sample summaries…</p>
  <p v-else-if="error" role="alert" class="text-red-300">{{ error }}</p>
  <template v-else-if="selectedSample">
    <nav aria-label="Sample companies" class="mb-6 flex flex-wrap gap-3">
      <button
        v-for="sample in samples"
        :key="sample.id"
        type="button"
        class="button"
        :aria-pressed="sample.id === selectedId"
        @click="selectedId = sample.id"
      >
        {{ sample.summary.metadata.company }}
      </button>
    </nav>

    <header class="mb-6">
      <p class="text-sm font-semibold tracking-wider text-accent">
        {{ [selectedSample.summary.metadata.ticker, selectedSample.summary.metadata.quarter].filter(Boolean).join(' · ') }}
      </p>
      <h2 class="mt-2 text-3xl font-semibold">{{ selectedSample.summary.metadata.company }}</h2>
      <p class="mt-2 text-sm text-muted">
        {{ selectedSample.summary.metadata.call_date }}
        <span v-if="selectedSample.summary.metadata.scrip_code">
          · Scrip {{ selectedSample.summary.metadata.scrip_code }}
        </span>
      </p>
      <a
        v-if="selectedSample.summary.metadata.source_url"
        :href="selectedSample.summary.metadata.source_url"
        target="_blank"
        rel="noopener noreferrer"
        class="nav-link mt-2 inline-block"
      >
        Original filing ↗
      </a>
    </header>

    <article class="divide-y divide-line rounded-xl border border-line bg-panel">
      <section v-for="[key, title] in sections" :key="key" class="px-6 py-5">
        <h3 class="mb-2 font-semibold">{{ title }}</h3>
        <ul v-if="selectedSample.summary[key].length" class="list-disc space-y-1 ps-5 text-muted">
          <li v-for="(item, index) in selectedSample.summary[key]" :key="index">{{ item }}</li>
        </ul>
        <p v-else class="text-muted">No items reported.</p>
      </section>

      <section class="px-6 py-5">
        <h3 class="mb-2 font-semibold">Key metrics</h3>
        <ul v-if="selectedSample.summary.key_metrics.length" class="list-disc space-y-1 ps-5 text-muted">
          <li v-for="(metric, index) in selectedSample.summary.key_metrics" :key="index">
            <strong>{{ metric.name }}</strong>
            · {{ [metric.value, metric.period, metric.speaker].filter(Boolean).join(' · ') }}
          </li>
        </ul>
        <p v-else class="text-muted">No items reported.</p>
      </section>

      <section class="space-y-3 px-6 py-5">
        <h3 class="font-semibold">Analyst Q&amp;A</h3>
        <div v-for="(item, index) in selectedSample.summary.analyst_qa" :key="index">
          <p class="font-medium">{{ item.analyst ? `${item.analyst} · ` : '' }}{{ item.question }}</p>
          <p class="text-muted">{{ item.answer }}</p>
        </div>
        <p v-if="!selectedSample.summary.analyst_qa.length" class="text-muted">No items reported.</p>
      </section>
    </article>
  </template>
</template>
