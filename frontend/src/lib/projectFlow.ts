// The video's own screen as the six steps (stage 2 of the creation flow): every step's
// state and fact - the server's word on what is made and what is old (P.flow, app/flow.py) with the live jobs of this
// project on top («идёт»: the page sees them as they run) - and «Что переснимется» before an edit that makes results
// old (POST /api/projects/{pid}/flow/cost): the dialog asks with the scenes, the frames and the minutes.
import { computed, reactive } from 'vue'
import { S, live } from './store'
import { P, flushSave } from './project'
import { post } from './api'
import { mins, mmss } from './format'
import { FLOW_IDS, type FlowCost, type FlowStep, type StepState, jobStep } from './flow'
import { t } from '../i18n'
import type { Job } from './types'

// a video's length in the line and on the ribbon: «15 с» under two minutes, «3:49» from there
export const lenText = (s: number) => (s < 120 ? `${Math.round(s)} ${t('common.s')}` : mmss(s))

export function useProjectFlow() {
  const pid = computed(() => P.proj?.id || '')
  // the jobs of this project going on now, newest first
  const jobs = computed<Job[]>(() => S.jobs.filter((j) => j.params?.project === pid.value && live(j)).sort((a, b) => (b.created || 0) - (a.created || 0)))
  const autoJob = computed(() => jobs.value.find((j) => j.kind === 'autopilot'))
  // the autopilot stands and waits for the user: the step, and the question of the hero's pick
  const askStep = computed<FlowStep | null>(() => (!autoJob.value && P.flow?.paused ? P.flow.wait : null))
  const ask = computed(() => (askStep.value ? P.flow?.ask || null : null))
  // the step a job works on now: the autopilot's own first, else the newest job's
  const runJob = computed(() => autoJob.value || jobs.value.find((j) => jobStep(j)))
  const runStep = computed<FlowStep | null>(() => (runJob.value ? jobStep(runJob.value) : null))
  const facts = computed(() => Object.fromEntries((P.flow?.steps || []).map((x) => [x.id, x])) as unknown as Record<FlowStep, Record<string, any>>)
  const states = computed(() => Object.fromEntries(FLOW_IDS.map((s) => {
    const f = facts.value[s]
    const st: StepState = runStep.value === s ? 'run' : askStep.value === s ? 'wait' : f?.state === 'wait' ? 'todo' : f?.state || 'todo'
    return [s, st]
  })) as Record<FlowStep, StepState>)

  // a job's count: «2 из 3» (frames drawn, scenes shot)
  function count(j: Job | undefined): string {
    const pr = (j?.progress || {}) as any
    if (pr.scenes?.length) return t('flow.v.of', { k: pr.scenes.filter((x: any) => ['done', 'cached'].includes(x.status)).length, n: pr.scenes.length })
    if (pr.total) return t('flow.v.of', { k: pr.done || 0, n: pr.total })
    return ''
  }
  const plural = (key: string, n: number) => t(key, { n }, n)
  function fact(s: FlowStep): string {
    const f = facts.value[s] || {}, st = states.value[s]
    if (st === 'wait') return t('flow.v.waits')
    if (st === 'run') { const c = count(runJob.value); return c ? t(`flow.v.run.${s}`, { c }) : t('flow.v.runNow') }
    switch (s) {
      case 'script':
        if (!f.scenes) return t('flow.v.none')
        return f.written < f.scenes ? t('flow.v.written', { k: f.written, n: f.scenes }) : plural('flow.fact.scenes', f.scenes)
      case 'cast': {
        if (st === 'off') return t('flow.v.nobody')
        if (st === 'stale') return plural('flow.v.castStale', f.stale)
        const names = (f.names || []).filter(Boolean) as string[]
        if (names.length) return names.length > 2 ? `${names.slice(0, 2).join(', ')} +${names.length - 2}` : names.join(', ')
        return f.n ? plural('flow.v.heroes', f.n) : t('flow.v.none')
      }
      case 'places':
        if (st === 'off') return t('flow.v.noPlaces')
        if (st === 'stale') return plural('flow.v.placesStale', f.stale)
        return st === 'done' ? plural('flow.v.places', f.n) : t('flow.v.drawnOf', { k: f.drawn, n: f.n })
      case 'frames':
        if (st === 'off') return t('flow.v.noFrames')
        if (st === 'stale') return plural('flow.v.framesStale', f.stale)
        return t('flow.v.of', { k: f.drawn, n: f.n })
      case 'shoot':
        if (st === 'stale') return plural('flow.v.shotStale', f.stale)
        if (st === 'done') return t('flow.v.shot', { k: f.n, n: f.n })
        return f.shot ? t('flow.v.shot', { k: f.shot, n: f.n }) : f.secs ? `≈ ${mins(f.secs)}` : t('flow.v.none')
      default:
        if (st === 'stale') return t('flow.v.rebuild')
        if (st === 'done') return [f.duration ? lenText(f.duration) : '', f.out].filter(Boolean).join(' · ')
        return facts.value.script?.seconds ? lenText(facts.value.script.seconds) : t('flow.v.none')
    }
  }
  // the scenes that could not be shot and are not shot since: the video is built without them (render.run)
  const failed = computed(() => (facts.value.shoot?.failed || []) as { index: number; id: string; why: string }[])
  const items = computed(() => FLOW_IDS.map((s) => ({ id: s, name: t(`flow.step.${s}`), fact: fact(s), st: states.value[s], title: P.flow?.notes?.[s], note: !!P.flow?.notes?.[s] || (s === 'shoot' && failed.value.length > 0) })))
  const staleSteps = computed(() => FLOW_IDS.filter((s) => states.value[s] === 'stale'))
  return { pid, jobs, autoJob, ask, askStep, runJob, runStep, facts, states, items, staleSteps, failed, count }
}

// ---- «Что переснимется»: the dialog's state (FlowCostAsk.vue reads it)
export const COST = reactive({ open: false, title: '', data: null as FlowCost | null, busy: false, resolve: null as null | ((ok: boolean) => void) })

// Before an edit that may make results old: the server's word on what it costs; nothing becomes old - true at once,
// else the dialog asks (true: go on). The server could not tell (an error): the edit goes on without asking, as before.
export async function confirmCost(title: string, edit: { settings?: Record<string, unknown>; pick?: { cast: number; file: string }; actor?: { cast: number; id: string }; refresh?: number }): Promise<boolean> {
  if (!P.proj?.plan) return true
  let c: FlowCost
  try { await flushSave(); c = await post<FlowCost>(`/api/projects/${P.proj.id}/flow/cost`, edit) } catch { return true }
  if (c.nothing) return true
  return new Promise((resolve) => Object.assign(COST, { open: true, title, data: c, resolve }))
}
export function answerCost(ok: boolean) {
  const r = COST.resolve
  Object.assign(COST, { open: false, data: null, resolve: null })
  r?.(ok)
}
