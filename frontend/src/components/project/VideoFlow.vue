<script setup lang="ts">
// The video's ribbon on its own screen: the six steps with their state and fact
// (FlowRibbon.vue, the home's own ribbon; lib/projectFlow.ts), a step pressed opens its panel; beside it
// «Останавливаться: никогда · на ключевых · на каждом шаге» (the level the next «Продолжить» / «Дальше» goes with:
// PUT /api/projects/{pid}/autopilot) and the one main button, whose word follows the state: «Остановить» while it goes
// by itself, «Снимать · ≈ time» at the storyboard, «Дальше» at another stop, «Продолжить» after a stop, an error or a
// restart (what became old is shown first, lib/resume.ts), «Переснять эти» for the scenes that could not be shot,
// «Обновить устаревшее» / «Переснять устаревшее» after an edit, «Снять ролик» when shots are left, «Открыть ролик»
// when all is done.
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import Icon from '../Icon.vue'
import FlowRibbon from '../FlowRibbon.vue'
import ShootConfirm from '../board/ShootConfirm.vue'
import { S, banner, pollJobs, queueText } from '../../lib/store'
import { api, post } from '../../lib/api'
import { P, flushSave, startRender } from '../../lib/project'
import { useShoot } from '../../lib/shoot'
import { useProjectFlow } from '../../lib/projectFlow'
import { STOPS, type FlowStep, type Stops, flowOfStage } from '../../lib/flow'
import { long, mins } from '../../lib/format'
import { readyAt, resumeAuto } from '../../lib/resume'
import type { Job, Plan } from '../../lib/types'

const props = defineProps<{ p: Plan | null }>()
const emit = defineEmits<{ open: [FlowStep] }>()
const { t } = useI18n()
const F = useProjectFlow()
const flow = computed(() => P.flow)
const stepName = (s?: FlowStep | null) => (s ? t(`flow.step.${s}`) : '')

// ---- the shooting's word and time (lib/shoot.ts, as the shooting panel had them); only with a storyboard
const noPlan: Plan = { scenes: [] } as unknown as Plan
const shootUse = useShoot(() => props.p || noPlan)
const ask = ref(false)
const shoot = () => { if (shootUse.quick.value) startRender(); else ask.value = true }
const eta = computed(() => (props.p ? shootUse.eta(shootUse.cur.value) : 0))
// the autopilot stopped in its shooting and the rest was shot by «Снять»: nothing is left for it
const shotElse = computed(() => flow.value?.stage === 'render' && F.facts.value.edit?.state === 'done')
const spare = computed(() => (shootUse.est.value?.to_shoot ? shootUse.est.value.spare || 0 : 0))

// ---- actions
async function stopJob() {
  const j = F.runJob.value || F.jobs.value[0]
  if (!j || !confirm(t('flow.v.stopAsk'))) return
  try { await post(`/api/jobs/${j.id}/cancel`); await pollJobs() } catch (e) { banner((e as Error).message) }
}
async function stopAfter() {
  const j = F.runJob.value
  if (!j) return
  try { await post(`/api/jobs/${j.id}/stop-after`); await pollJobs() } catch (e) { banner((e as Error).message) }
}
const resuming = ref(false)
async function resume() {
  resuming.value = true
  try { await resumeAuto(F.pid.value) } finally { resuming.value = false }
}
async function redrawFrames() {
  const at = (F.facts.value.frames?.stale_at || []) as number[]
  if (!at.length) return
  try { await flushSave(); S.jobs = [...S.jobs, await post(`/api/projects/${F.pid.value}/frames`, { scenes: at })] } catch (e) { banner((e as Error).message) }
}

// ---- the one button: its word, its look and what it does, by the state
type Main = { label: string; icon: string; quiet?: boolean; disabled?: boolean; title?: string; run: () => void }
const renderJob = computed(() => { const j = F.runJob.value; return j && (j.kind === 'render' || (j.kind === 'autopilot' && (j.progress as any)?.auto?.stage === 'render')) ? j : null })
const main = computed<Main | null>(() => {
  const f = flow.value, a = F.ask.value
  if (renderJob.value) return renderJob.value.stop_after ? { label: t('video.willStopAfter'), icon: 'stop', quiet: true, disabled: true, run: () => {} }
    : { label: t('flow.v.main.stopAfter'), icon: 'stop', quiet: true, title: t('flow.v.stopAfterTitle'), run: stopAfter }
  if (F.jobs.value.length) return { label: t('flow.v.main.stop'), icon: 'stop', quiet: true, run: stopJob }
  if (P.after?.pid === F.pid.value) return { label: t('board.pre.waiting'), icon: 'clock', quiet: true, disabled: true, run: () => {} }
  if (f?.paused && f.stage === 'storyboard') return { label: `${t('flow.v.main.shoot')} · ≈ ${long(eta.value + spare.value)}`, icon: 'clapper', disabled: resuming.value, run: resume }
  if (f?.paused) return { label: a ? t(a.best ? 'flow.v.main.nextMarked' : 'flow.v.main.nextPhoto') : t('flow.v.main.next'), icon: 'play', disabled: resuming.value, run: resume }
  if (f && !f.finished && (f.error || (f.stage && !shotElse.value))) return { label: t('flow.v.main.resume'), icon: 'play', disabled: resuming.value, run: resume }
  if (!props.p) return null
  const st = F.states.value
  // the older pictures first: a scene shot from an old frame would be shot once more
  if (f?.auto && f.finished && (st.places === 'stale' || st.frames === 'stale')) return { label: t('flow.v.main.update'), icon: 'retake', disabled: resuming.value, run: resume }
  if (F.failed.value.length && st.frames !== 'stale') return { label: `${t('resume.failGo')} · ≈ ${long(eta.value + spare.value)}`, icon: 'retake', run: () => startRender() }
  if (st.frames === 'stale') return { label: `${t('flow.v.main.redraw')} · ≈ ${mins(F.facts.value.frames?.secs || 0)}`, icon: 'retake', run: redrawFrames }
  if (st.shoot === 'stale' || st.edit === 'stale') return { label: `${t('flow.v.main.redo')} · ≈ ${long(eta.value + spare.value)}`, icon: 'retake', run: shoot }
  const open = (['cast', 'places'] as FlowStep[]).find((s) => st[s] === 'stale')
  if (open) return { label: t('flow.v.main.open', { step: stepName(open) }), icon: 'forward', quiet: true, run: () => emit('open', open) }
  if (shootUse.done.value) return { label: t('flow.v.main.done'), icon: 'play', run: () => emit('open', 'edit') }
  return { label: `${shootUse.mainLabel.value} · ≈ ${long(eta.value + spare.value)}`, icon: shootUse.mainIcon.value, run: shoot }
})

// ---- the line beside it
// the hour it is ready by: only when the job goes to the video's end by itself
const toEnd = (j: Job) => j.kind === 'render' || (j.progress as any)?.auto?.stops === 'never' || (j.progress as any)?.auto?.stage === 'render'
const left = (j?: Job) => (j && j.estimate > j.elapsed ? t('flow.v.status.left', { t: long(j.estimate - j.elapsed) }) + (toEnd(j) && j.estimate - j.elapsed > 300 ? `, ${t('resume.ready', { at: readyAt(j.estimate - j.elapsed, 0) })}` : '') : '')
const status = computed(() => {
  const f = flow.value, a = F.ask.value, j = F.runJob.value
  if (F.autoJob.value) {
    if (F.autoJob.value.status === 'queued') return queueText(F.autoJob.value)
    return [t('flow.v.status.auto', { step: stepName(F.runStep.value) || '…' }), F.count(F.autoJob.value), left(F.autoJob.value)].filter(Boolean).join(' · ')
  }
  if (j) return [j.status === 'queued' ? queueText(j) : t('flow.v.status.job', { step: stepName(F.runStep.value) }), F.count(j), left(j)].filter(Boolean).join(' · ')
  const at = stepName(flowOfStage(f?.stage))
  if (a) return t('flow.v.status.askHero')
  if (f?.paused && f.stage === 'storyboard') return t('flow.v.status.storyboard')
  if (f?.paused) return t('flow.v.status.paused', { step: at })
  if (f && !f.finished && f.error) return t('flow.v.status.error', { step: at })
  if (f && !f.finished && f.stage && !shotElse.value) return t('flow.v.status.stopped', { step: at })
  if (F.failed.value.length) return t('resume.failH', { k: (props.p?.scenes.length || 0) - F.failed.value.length, n: props.p?.scenes.length || 0 })
  if (F.staleSteps.value.length) return t('flow.v.status.stale', { list: F.staleSteps.value.map((s) => stepName(s)).join(', ') })
  if (props.p && shootUse.done.value) {
    const x = f?.times
    return !x ? t('flow.v.status.done') : long(x.promised) === long(x.actual) ? t('resume.pastSame', { a: long(x.actual) }) : t('resume.past', { p: long(x.promised), a: long(x.actual) })
  }
  return ''
})

// ---- «Останавливаться»: the stored level for the next «Продолжить»
const saving = ref(false)
async function setStops(s: Stops) {
  if (!flow.value || flow.value.stops === s) return
  saving.value = true
  try { P.flow = await api(`/api/projects/${F.pid.value}/autopilot`, { method: 'PUT', body: { stops: s } }) } catch (e) { banner((e as Error).message) } finally { saving.value = false }
}
</script>

<template>
  <section class="vfl" :aria-label="t('flow.stepsAria')">
    <FlowRibbon class="vfl-steps" :items="F.items.value" :selected="P.tab" interactive :label="t('flow.stepsAria')" @pick="emit('open', $event)" />
    <div class="vfl-side">
      <div v-if="flow?.auto" class="vfl-stops" :title="t('flow.v.stopsTitle')"><span class="vfl-lbl" id="vfl-stops-l">{{ t('flow.v.stopsLabel') }}</span>
        <span class="fl-seg" role="radiogroup" aria-labelledby="vfl-stops-l">
          <button v-for="s in STOPS" :key="s" type="button" role="radio" :aria-checked="flow.stops === s" :disabled="saving" @click="setStops(s)">{{ t(`flow.v.stops.${s}`) }}</button></span></div>
      <div class="vfl-go">
        <span v-if="status" class="vfl-status" :class="{ warn: !!flow?.error && !flow.finished && !F.jobs.value.length }" role="status">{{ status }}</span>
        <button v-if="main" type="button" class="vfl-main" :class="{ quiet: main.quiet }" :disabled="main.disabled" :title="main.title" @click="main.run()"><Icon :name="main.icon" :size="16" />{{ main.label }}</button>
      </div>
    </div>
    <ShootConfirm v-if="p" :p="p" :open="ask" @close="ask = false" />
  </section>
</template>
