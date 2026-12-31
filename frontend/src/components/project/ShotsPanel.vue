<script setup lang="ts">
// «Съёмка»'s progress on the video's screen (what the video page showed): how much is shot and the time left, the
// stages of a shoot going on (the model, the scenes, the assembly, the music, the output), its error, «Остановить
// сразу», and every scene's shot - from the live job, else from the last render (lib/shots.ts); a shot pressed plays.
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import Icon from '../Icon.vue'
import SendTo from '../SendTo.vue'
import { S, banner, pollJobs, queueText } from '../../lib/store'
import { post } from '../../lib/api'
import { P, file, outLabel } from '../../lib/project'
import { useShots } from '../../lib/shots'
import { QL } from '../../lib/consts'
import { dur, mins } from '../../lib/format'
import type { Plan } from '../../lib/types'

const props = defineProps<{ p: Plan }>()
const { t } = useI18n()
const { q, saved, job, run, last, rows, ready, curIdx, sceneLeft, shot } = useShots(() => P.proj!.id)
const est = computed(() => P.est && P.est[q.value])
const n = computed(() => props.p.scenes.length)
const out = computed(() => (P.proj ? outLabel(P.proj.settings) : ''))
const asShot = computed(() => out.value === t('video.asShot'))
const allDone = computed(() => !!(est.value && est.value.to_shoot === 0 && !est.value.remix && !est.value.refinish && saved.value && saved.value.complete))

const left = computed(() => {
  const j = run.value
  if (!j) return 0
  return Math.max(0, rows.value.reduce((a, r) => a + (r.status === 'queued' ? r.estimate || 0 : 0), 0)
    + (curIdx.value >= 0 ? sceneLeft(rows.value[curIdx.value]) : 0)
    + (['assembling', 'upscaling'].includes(j.progress?.stage) ? 0 : 15))
})
const stage = computed(() => (run.value && run.value.progress ? run.value.progress.stage : saved.value ? 'done' : ''))
const stages = computed(() => {
  const j = run.value, sv = saved.value, e = est.value, list: { state: string; text: string; note: string }[] = []
  list.push({ state: 'ok', text: t('video.stage.board'), note: t('video.scenesN', n.value) })
  if (j) list.push({ state: j.phase === 'starting' || j.phase === 'loading' ? 'now' : 'ok', text: t('video.stage.model'), note: j.phase === 'starting' ? t('video.stage.starting') : j.phase === 'loading' ? t('video.stage.loading') : t('video.stage.inMemory') })
  list.push({ state: ready.value === n.value ? 'ok' : j && stage.value === 'shooting' ? 'now' : '', text: t('video.stage.scenes', { n: n.value }), note: `${ready.value} / ${n.value}` })
  list.push({ state: stage.value === 'assembling' ? 'now' : !j && sv && sv.video && !(e && e.reedit) ? 'ok' : '', text: P.proj?.edit ? t('video.stage.joinMontage') : t('video.stage.join'),
    note: e && e.reedit && !j ? t('video.stage.montageChanged') : sv && sv.video && !j ? '' : `~5 ${t('common.s')}` })
  const track = P.proj?.settings.track
  if (track) list.push({ state: stage.value === 'mixing' ? 'now' : !j && sv && sv.track_sig && !(e && e.remix) ? 'ok' : '', text: t('video.stage.music', { name: track.name }),
    note: e && e.remix && !e.reedit && !j ? t('video.stage.trackChanged') : !j && sv && sv.track_sig ? '' : `~3 ${t('common.s')}` })
  if (!asShot.value) list.push({ state: stage.value === 'upscaling' || stage.value === 'interpolating' ? 'now' : sv && sv.video_up && !j && !(e && e.refinish) ? 'ok' : '',
    text: out.value, note: e && e.refinish && !j ? t('video.stage.changed') : sv && sv.up_size && !j ? `${sv.up_size}${sv.fps === 48 ? ' · 48 fps' : ''}${sv.hdr ? ' · HDR10' : ''}` : '' })
  return list
})
function stopNow() { if (confirm(t('video.stopNowAsk'))) post(`/api/jobs/${job.value!.id}/cancel`).then(pollJobs).catch((e) => banner(e.message)) }

// the player: a shot picked, else the newest finished one
const player = ref<HTMLVideoElement | null>(null)
const picked = ref<string | null>(null)
const newest = computed(() => [...rows.value].reverse().find((r) => r.mp4)?.mp4 || null)
const shown = computed(() => picked.value || newest.value)
watch(newest, () => { if (run.value) picked.value = null })
function play(path: string) { picked.value = path; setTimeout(() => player.value?.play().catch(() => {}), 0) }
// «Инфо» under the player (like Weave's «Show info»): the shown shot's scene, model, seed and prompt, to copy and repeat
const info = computed(() => {
  const i = rows.value.findIndex((r) => r.mp4 && r.mp4 === shown.value), s = i >= 0 ? props.p.scenes[i] : null
  if (!s) return null
  const id = s.model || P.proj?.settings.video_model || 'h3'
  return { n: i + 1, seed: s.seed, prompt: s.prompt || '', model: S.cfg?.video_models.find((m) => m.id === id)?.name || id }
})
const infoCopied = ref(false)
watch(shown, () => { infoCopied.value = false })
async function copyInfo() {
  const x = info.value
  if (!x) return
  try { await navigator.clipboard.writeText(`${x.prompt}\n\nseed: ${x.seed} · ${x.model}`); infoCopied.value = true } catch { infoCopied.value = false }
}
</script>

<template>
  <div class="sp">
    <div class="sp-sum">
      <span class="lbl">{{ run ? t('video.left') : job ? queueText(job) : saved ? (saved.complete ? t('video.ready') : t('video.notAll')) : t('video.title') }}</span>
      <span class="big">{{ run ? `~${mins(left)}` : saved ? (saved.complete ? dur(saved.duration || p.seconds || saved.shots.length * 5) : `${saved.shots.length} / ${n}`) : `${ready} / ${n}` }}</span>
      <div class="bar"><i :style="{ width: `${Math.round((ready / Math.max(1, n)) * 100)}%` }" /></div>
      <span class="muted" style="font-size:13px">{{ QL[q] || q }} · {{ out }}</span>
      <ol v-if="run || !allDone" class="stages">
        <li v-for="x in stages" :key="x.text" :class="x.state"><span>{{ x.state === 'ok' ? '✓' : x.state === 'now' ? '●' : '○' }}</span><span>{{ x.text }}</span><span>{{ x.note }}</span></li>
      </ol>
      <div v-if="last && last.status === 'error'" class="warn-line"><Icon name="warn" :size="14" /><span>{{ last.error }}</span></div>
      <div v-if="saved && saved.up_error && !run" class="warn-line"><Icon name="warn" :size="14" /><span>{{ saved.up_error }}</span></div>
      <router-link v-if="ready || est?.scenes?.includes('cached')" class="btn" :to="`/p/${P.proj!.id}/review`" :title="t('review.linkTitle')"><Icon name="play" />{{ t('review.link') }}</router-link>
      <button v-if="job" type="button" class="btn danger" @click="stopNow"><Icon name="close" />{{ t('video.stopNow') }}</button>
    </div>
    <div class="sp-shots">
      <div v-if="shown" class="player" :style="{ aspectRatio: (P.proj!.settings.aspect || '16:9').replace(':', ' / ') }"><video ref="player" :src="file(shown)" controls playsinline />
        <SendTo class="sd-send" :video="() => player" /></div>
      <details v-if="info" class="sp-info"><summary><Icon name="note" :size="14" />{{ t('video.info.title', { n: info.n }) }}<small>seed {{ info.seed }} · {{ info.model }}</small></summary>
        <p class="sp-prompt">{{ info.prompt || t('video.info.noPrompt') }}</p>
        <button type="button" class="btn" @click="copyInfo"><Icon name="copy" :size="14" />{{ infoCopied ? t('video.info.copied') : t('video.info.copy') }}</button></details>
      <div class="shots" :style="{ '--cols': Math.min(n, 6) }">
        <figure v-for="(r, i) in rows" :key="i" class="shot" :class="{ now: r.status === 'running' }" :data-play="r.mp4 || undefined" :tabindex="r.mp4 ? 0 : undefined" :role="r.mp4 ? 'button' : undefined" :aria-label="r.mp4 ? t('idea.sceneN', { n: i + 1 }) : undefined" @keydown.enter.space.prevent="r.mp4 && play(r.mp4)" @click="r.mp4 && play(r.mp4)">
          <div class="thumb"><img v-if="r.png" :src="file(r.png)" :alt="t('idea.sceneN', { n: i + 1 })"><span v-if="shot(r, i).pct !== null">{{ shot(r, i).pct }}%</span></div>
          <figcaption><b>{{ i + 1 }}</b><span :class="shot(r, i).tone">{{ shot(r, i).st }}</span><small v-if="shot(r, i).cap" :title="shot(r, i).cap">{{ shot(r, i).cap }}</small></figcaption></figure>
      </div>
    </div>
  </div>
</template>
