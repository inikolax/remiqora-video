<script setup lang="ts">
// «Выберите героя» of «Сделать ролик» (app/autopilot.py): the tries with their face match to the photo and the one the
// studio would take; a try pressed is the hero and the autopilot goes on, «Другие кандидаты» draws more. The project
// waits here for as long as it takes; «Дальше» of the ribbon takes the marked one. POST …/autopilot/answer.
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import Icon from './Icon.vue'
import { post } from '../lib/api'
import { banner, pollJobs } from '../lib/store'

const props = defineProps<{ pid: string; ask: Record<string, any> }>()
const { t } = useI18n()

const sending = ref(false)
async function answer(body: Record<string, unknown>) {
  sending.value = true
  try { await post(`/api/projects/${props.pid}/autopilot/answer`, body); await pollJobs() } catch (e) { banner((e as Error).message) } finally { sending.value = false }
}

const tries = computed(() => (props.ask.tries || []) as { file: string; faces?: number; sim?: number | null }[])
const fileUrl = (f: string) => `/api/projects/${props.pid}/files/${encodeURIComponent(f)}`
function note(x: { faces?: number; sim?: number | null }) {
  if (x.sim != null) return t('home.match', { p: Math.round(x.sim * 100) })
  return x.faces === 0 ? t('home.noFace') : x.faces && x.faces > 1 ? t('home.twoFaces') : t('home.oneFace')
}
</script>

<template>
  <section class="ask is-hero" role="region" :aria-label="t('home.heroTitle')">
    <div class="ask-head"><div><h2>{{ t('home.heroTitle') }}</h2>
      <p>{{ ask.photo ? t('home.heroPhoto', { n: tries.length }) : t('home.heroWords', { n: tries.length }) }}</p></div></div>
    <div class="ask-body">
      <div class="ask-tries">
        <button v-for="(x, i) in tries" :key="x.file" type="button" class="ask-try" :class="{ best: x.file === ask.best }" :disabled="sending"
          :aria-label="[t('home.tryN', { n: i + 1 }), note(x), x.file === ask.best ? t('home.takeMark') : ''].filter(Boolean).join(', ')" @click="answer({ pick: x.file })">
          <img :src="fileUrl(x.file)" alt="">
          <span v-if="x.file === ask.best" class="ask-mark">{{ t('home.takeMark') }}</span>
          <span class="ask-note" :class="{ good: x.sim != null && x.sim >= 0.5 }">{{ note(x) }}</span>
        </button>
      </div>
      <aside class="ask-next">
        <b>{{ t('home.nextTitle') }}</b>
        <p>{{ ask.best ? t('home.heroNext') : t('home.heroNextNone') }}</p>
        <button type="button" class="btn" :disabled="sending" @click="answer({ more: true })"><Icon name="retake" :size="13" />{{ t('home.moreTries') }}</button>
      </aside>
    </div>
  </section>
</template>

<style scoped>
.ask { display: flex; flex-direction: column; gap: 14px; padding: 18px 20px; border: 1.5px solid var(--accent); border-radius: 16px; background: var(--panel); }
.ask-head { display: flex; gap: 16px; align-items: flex-start; justify-content: space-between; flex-wrap: wrap; }
.ask-head h2 { margin: 0 0 4px; font-size: 22px; }
.ask-head p { margin: 0; color: var(--soft); font-size: 14px; max-width: 70ch; }
.ask-body { display: flex; flex-wrap: wrap; gap: 16px; align-items: flex-start; }
.ask-body > :first-child { flex: 999 1 340px; min-width: 0; }
.ask-next { flex: 1 1 260px; }
.ask-tries { display: grid; grid-template-columns: repeat(auto-fill, minmax(132px, 1fr)); gap: 12px; }
.ask-try { position: relative; display: flex; flex-direction: column; padding: 0; overflow: hidden; border: 1px solid var(--rule-2); border-radius: 12px; background: var(--panel-2, var(--panel)); cursor: pointer; text-align: left; color: inherit; }
.ask-try:hover:not(:disabled) { border-color: var(--accent-hi, var(--accent)); }
.ask-try.best { border: 2px solid var(--accent); }
.ask-try img { width: 100%; aspect-ratio: 4 / 3; object-fit: cover; display: block; }
.ask-mark { position: absolute; top: 8px; right: 8px; padding: 2px 8px; border-radius: 99px; background: var(--accent); color: #fff; font-size: 11px; }
.ask-note { padding: 8px 10px; font-size: 13px; font-weight: 600; }
.ask-note.good { color: var(--ok); }
.ask-next { display: flex; flex-direction: column; gap: 10px; padding: 14px; border: 1px solid var(--rule-2); border-radius: 12px; }
.ask-next p { margin: 0; font-size: 13px; color: var(--soft); }
.ask-next small { font-size: 12px; }
</style>
