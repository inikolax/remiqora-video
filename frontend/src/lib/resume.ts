// The autopilot's time and «Продолжить» by fact: what «Сделать ролик» promises («≈ 1 ч 30 мин, с запасом на дубли
// ≈ 1 ч 45 мин, готово к 03:40»; «примерно» while this computer has measured too few shots of the model) and what
// «Продолжить» will make again, shown before it is made (GET /api/projects/{pid}/autopilot/left, LeftAsk.vue).
import { reactive } from 'vue'
import { S, banner, live } from './store'
import { P, flushSave } from './project'
import { api, post } from './api'
import { clock, long } from './format'
import { t } from '../i18n'

// what is before a new job in the queue, seconds
export const queueSecs = () => S.jobs.filter(live).reduce((s, j) => s + Math.max(0, (j.estimate || 0) - (j.status === 'running' ? j.elapsed || 0 : 0)), 0)
// when `secs` of work started now, after the queue, is ready: «03:40»
export const readyAt = (secs: number, queued = queueSecs()) => clock(Date.now() / 1000 + queued + secs)

// `secs` without the `spare`; `ready`: the work goes to its end by itself, so its hour can be named
export function promise(secs: number, spare = 0, rough = false, ready = true): string {
  const near = t(rough ? 'resume.about' : 'resume.near', { t: long(secs) })
  const more = spare > 30 && long(secs) !== long(secs + spare) ? t('resume.spare', { t: long(secs + spare) }) : ''
  return [near, more, ready ? t('resume.ready', { at: readyAt(secs + spare) }) : ''].filter(Boolean).join(', ')
}

export interface Left {
  places: string[]; frames: number[]; redraw: number[]; reshoot: number[]; shoot: number[]; montage: boolean; seconds: number; spare: number
  rough: boolean; unwritten: number; heroes: number; again: boolean; drawn: number
}
export const LEFT = reactive({ open: false, data: null as Left | null, resolve: null as null | ((ok: boolean) => void) })
export function answerLeft(ok: boolean) {
  const r = LEFT.resolve
  Object.assign(LEFT, { open: false, data: null, resolve: null })
  r?.(ok)
}

// «Продолжить» / «Дальше» / «Снимать» of project `pid`: work made before that will be made anew is shown first
export async function resumeAuto(pid: string): Promise<boolean> {
  try {
    if (P.proj?.id === pid) await flushSave()
    const left = await api<Left>(`/api/projects/${pid}/autopilot/left`)
    if (left.again || left.frames.length) {
      const ok = await new Promise<boolean>((resolve) => Object.assign(LEFT, { open: true, data: left, resolve }))
      if (!ok) return false
    }
    S.jobs = [...S.jobs, await post(`/api/projects/${pid}/autopilot`)]
    return true
  } catch (e) { banner((e as Error).message); return false }
}
