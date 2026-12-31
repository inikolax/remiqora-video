<script setup lang="ts">
// «Выпуск» (#/p/<id>/release, #/g/<id>/release[?node=]): a finished video to files and words ready to post, on one
// screen. The server's view (app/publish.py) says what is made and what is stale; nothing is made by opening it (the
// loudness is only measured). While a file or the writer's words are being made the view is asked again each second.
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { useI18n } from 'vue-i18n'
import Icon from '../components/Icon.vue'
import ReleasePlayer from '../components/release/ReleasePlayer.vue'
import ReadyList from '../components/release/ReadyList.vue'
import CoverPicker from '../components/release/CoverPicker.vue'
import CopyForm from '../components/release/CopyForm.vue'
import ReleaseFiles from '../components/release/ReleaseFiles.vue'
import { api } from '../lib/api'
import { S, banner, onJobEnd, pollJobs } from '../lib/store'
import type { Loudness, ReleaseView, Words } from '../lib/release'

const props = defineProps<{ id: string }>()
const route = useRoute()
const { t } = useI18n()
const canvas = computed(() => route.name === 'grelease')
const node = computed(() => (canvas.value && typeof route.query.node === 'string' ? route.query.node : ''))
const url = (tail = '') => `/api/projects/${props.id}/release${tail}${node.value ? `?node=${encodeURIComponent(node.value)}` : ''}`
const back = computed(() => (canvas.value ? `/g/${props.id}` : `/p/${props.id}`))

const view = ref<ReleaseView | null>(null)
const failed = ref('')
const loudness = ref<Loudness | null>(null)
const loudnessError = ref('')
const at = ref(0)
const coverSaving = ref(false)
const coverError = ref('')
const player = ref<InstanceType<typeof ReleasePlayer> | null>(null)

let timer = 0
let alive = true
let seen = ''   // the video version the frame and the loudness belong to
function take(v: ReleaseView) {
  if (v.id !== props.id || !alive) return
  view.value = v
  failed.value = ''
  const sig = v.video?.sig || ''
  if (sig !== seen) {
    seen = sig
    at.value = v.cover && !v.cover.stale ? v.cover.at : v.cover_default
    loudness.value = null
    if (sig) measure()
  }
  clearTimeout(timer)
  if (Object.keys(v.busy).length) timer = window.setTimeout(load, 1000)
}
async function load() {
  try { take(await api<ReleaseView>(url())) } catch (e) {
    if (!view.value) failed.value = (e as Error).message
    else { clearTimeout(timer); timer = window.setTimeout(load, 3000) }
  }
}
async function measure() {
  const sig = seen
  loudnessError.value = ''
  try {
    const r = await api<Loudness>(url('/loudness'))
    if (sig === seen) loudness.value = r
  } catch (e) { if (sig === seen) loudnessError.value = (e as Error).message }
}

async function act(tail: string, body?: unknown, method = 'POST') {
  try { take(await api<ReleaseView>(url(tail), { method, body })) } catch (e) { banner((e as Error).message) }
}
const save = async (w: Words) => {
  const v = await api<ReleaseView>(url('/copy'), { method: 'PUT', body: w })
  take(v)
  return v
}
async function suggest() {
  await act('/suggest', { model: S.llm })
  pollJobs()
}
async function saveCover(s: number) {
  coverSaving.value = true
  coverError.value = ''
  try { take(await api<ReleaseView>(url('/cover'), { method: 'POST', body: { at: s } })) } catch (e) { coverError.value = (e as Error).message }
  coverSaving.value = false
}
function seek(s: number) {
  at.value = s
  player.value?.seek(s)
}
// the frame the player stands on when it opens and when the cover's moment is known
function ready() { if (at.value) player.value?.seek(at.value) }

watch(() => [props.id, node.value, route.name], () => {
  view.value = null
  failed.value = ''
  seen = ''
  clearTimeout(timer)
  load()
}, { immediate: true })
watch(player, (p) => p && setTimeout(ready, 0))
const off = onJobEnd((j) => { if (j.params?.project === props.id) load() })
onBeforeUnmount(() => { alive = false; clearTimeout(timer); off() })
</script>

<template>
  <main class="rel">
    <header class="rel-head">
      <router-link :to="back" class="ghost rel-back"><Icon name="back" />{{ t(canvas ? 'release.backCanvas' : 'release.back') }}</router-link>
      <h1>{{ t('release.title') }}</h1>
      <span v-if="view" class="rel-name" :title="view.name">{{ view.name }}</span>
      <span class="muted rel-local">{{ t('release.local') }}</span>
    </header>

    <div v-if="failed" class="rel-card rel-empty" role="alert">
      <p class="error">{{ t('release.loadFailed', { msg: failed }) }}</p>
      <button type="button" class="btn" @click="load"><Icon name="reset" />{{ t('release.retry') }}</button>
    </div>

    <div v-else-if="!view" class="rel-grid" aria-busy="true">
      <span class="sr" role="status">{{ t('release.loading') }}</span>
      <div class="rel-ghost rel-ghost-video" />
      <div class="rel-col"><div class="rel-ghost" /><div class="rel-ghost" /><div class="rel-ghost" /></div>
    </div>

    <div v-else-if="!view.video" class="rel-card rel-empty">
      <Icon name="film" :size="28" />
      <h2>{{ t('release.none.title') }}</h2>
      <p class="muted">{{ t(canvas ? 'release.none.canvas' : 'release.none.board') }}</p>
      <router-link class="btn" :to="canvas ? back : `/p/${id}?step=video`"><Icon name="clapper" />{{ t(canvas ? 'release.none.toCanvas' : 'release.none.toShoot') }}</router-link>
    </div>

    <div v-else class="rel-grid" :class="{ wide: view.video.width >= view.video.height }">
      <div class="rel-left"><ReleasePlayer :key="view.video.url" ref="player" :video="view.video" @time="at = $event" /></div>
      <div class="rel-col">
        <ReadyList :view="view" :loudness="loudness" :loudness-error="loudnessError" />
        <CoverPicker :view="view" :at="at" :saving="coverSaving" :error="coverError" @seek="seek" @save="saveCover" />
        <CopyForm :key="id + node" :view="view" :save="save" @suggest="suggest" @dismiss="act('/suggestion', undefined, 'DELETE')" />
        <ReleaseFiles :view="view" :loudness="loudness" :loudness-error="loudnessError" @even="act('/loudness')" @phone="(mb) => act('/phone', { max_mb: mb })" @measure="measure" />
      </div>
    </div>
  </main>
</template>

<style scoped>
.rel { max-width: 1240px; margin: 0 auto; padding: 22px 28px 40px; display: flex; flex-direction: column; gap: 18px; }
.rel-head { display: flex; align-items: center; flex-wrap: wrap; gap: 6px 14px; }
.rel-head h1 { margin: 0; font-size: 20px; font-weight: 600; }
.rel-back { text-decoration: none; margin-left: -10px; }
.rel-name { color: var(--soft); min-width: 0; max-width: min(460px, 100%); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.rel-local { margin-left: auto; font-size: 12.5px; }
.rel-grid { display: grid; grid-template-columns: minmax(300px, 400px) minmax(0, 1fr); gap: 22px; align-items: start; }
.rel-grid.wide { grid-template-columns: minmax(0, 1.05fr) minmax(0, 1fr); }
.rel-left { position: sticky; top: 14px; min-width: 0; }
.rel-col { display: flex; flex-direction: column; gap: 14px; min-width: 0; }
.rel :deep(.rel-card) { border: 1px solid var(--rule); border-radius: 14px; background: var(--panel); padding: 16px 18px; display: flex; flex-direction: column; gap: 12px; scroll-margin: 20px; }
.rel :deep(.rel-card h2) { margin: 0; font-size: 15px; font-weight: 600; display: flex; align-items: center; gap: 6px; }
.rel :deep(.rel-small) { margin: 0; font-size: 12.5px; }
.rel :deep(.error) { margin: 0; font-size: 13px; overflow-wrap: anywhere; }
/* work going on: a thin running line, not a spinner over the screen */
.rel :deep(.rel-run) { height: 2px; border-radius: 1px; background: linear-gradient(90deg, transparent, var(--accent), transparent) 0 0 / 40% 100% no-repeat var(--field); animation: rel-run 1.4s linear infinite; }
@keyframes rel-run { from { background-position: -60% 0; } to { background-position: 160% 0; } }
.rel-empty { align-items: flex-start; max-width: 560px; }
.rel-empty p { margin: 0; }
.rel-ghost { height: 140px; border-radius: 14px; background: var(--panel); }
.rel-ghost-video { height: 70vh; }
.sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
@media (max-width: 860px) {
  .rel { padding: 14px 12px 32px; }
  .rel-grid, .rel-grid.wide { grid-template-columns: minmax(0, 1fr); }
  .rel-left { position: static; }
  .rel-local { margin-left: 0; width: 100%; }
}
</style>
