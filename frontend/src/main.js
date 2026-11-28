import { createApp } from 'vue'
import { createRouter, createWebHistory } from 'vue-router'
import App from './App.vue'
import Filings from './Filings.vue'
import Samples from './Samples.vue'
import Summary from './Summary.vue'
import './style.css'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', component: Filings },
    { path: '/transcripts/:id', component: Summary, props: true },
    { path: '/samples', component: Samples },
    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],
})

createApp(App).use(router).mount('#app')
