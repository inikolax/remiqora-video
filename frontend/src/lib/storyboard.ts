// «Раскадровка перед съёмкой»: the marks of the start frames (app/storyboard.py, its own storyboard.json), the other
// pictures offered for a scene, what applying and shooting take, the animatic. The work itself goes by the calls that
// were there: the board's removeScenes and rewriteScene, the frames' job, «Снять ролик» or the autopilot's «Продолжить».
import { computed, reactive } from 'vue'
import { api, post } from './api'
import { removeScenes, rewriteScene, rewritten } from './board'
import { P, dirtyScenes, flushSave, reloadProject, rewrite, scheduleSave, startRender } from './project'
import { resumeAuto } from './resume'
import { S, banner } from './store'
import type { Job, Scene } from './types'

export type Mark = 'keep' | 'redraw' | 'words' | 'drop'
export interface SavedMark { mark: Mark; note?: string; frame: string | null }
export interface Offer { done: boolean; items: { file: string; face: number | null; ok: boolean }[] }
export interface Row {
  id: string; at: number; seconds: number; state: 'drawn' | 'own' | 'portrait' | 'none' | 'text' | 'cont'
  from: number | null; file: string | null; stale: boolean; unlike: boolean; face: number | null; redraw: boolean; words: boolean
}
export interface Remark { kind: string; scenes: number[]; place?: string; name?: string; framing?: string; all?: number }
export interface Cost {
  redraw: number; pictures: number; draw_seconds: number; words: number; words_seconds: number; drop: number
  scenes: number; to_shoot: number; cached: number; seconds: number; spare: number; rough: boolean; per_scene: number
  quality: string; qualities: Record<string, number | null>; model: string; models: { id: string; name: string; seconds: number | null }[]
}
export interface Animatic { state: 'none' | 'stale' | 'ready'; file?: string | null; seconds?: number; sound?: boolean; too_long?: boolean }
interface Saved { marks: Record<string, SavedMark>; offers: Record<string, Offer> }
interface Page extends Saved {
  scenes: Row[]; remarks: Remark[]; missing: number[]; missing_seconds: number; stale_seconds: number
  budget: number; waits: boolean; draw_problem: string | null; animatic: Animatic
}

const blank = () => ({
  scenes: [] as Row[], marks: {} as Record<string, SavedMark>, offers: {} as Record<string, Offer>, remarks: [] as Remark[],
  missing: [] as number[], missing_seconds: 0, stale_seconds: 0, budget: 1, waits: false, draw_problem: null as string | null,
  animatic: { state: 'none' } as Animatic, cost: null as Cost | null, costBusy: false, busy: '' as '' | 'apply' | 'shoot' | 'animatic' | 'draw',
})
export const B = reactive({ pid: '', ...blank() })

export const sid = (s: Scene): string => s.id || `#${s.index}`
export const file = (name: string) => `/api/projects/${B.pid}/files/${name}`
const url = (path = '') => `/api/projects/${B.pid}/storyboard${path}`

// saves go one after another: two quick keys must not land out of order; a page read before a save is thrown away
let chain: Promise<unknown> = Promise.resolve()
let writes = 0
export async function loadBoard(pid: string) {
  if (B.pid !== pid) Object.assign(B, { pid, ...blank() })
  await chain
  const before = writes
  const d = await api<Page>(`/api/projects/${pid}/storyboard`)
  if (B.pid === pid && before === writes) Object.assign(B, d)
}
export const refresh = () => loadBoard(B.pid).catch((e) => banner((e as Error).message))
function call(method: string, path: string, body?: unknown): Promise<boolean> {
  const pid = B.pid, u = url(path)
  writes++
  const next = chain.then(async () => {
    try {
      const d = await api<Saved>(u, { method, body })
      if (B.pid === pid) { B.marks = d.marks; B.offers = d.offers }
      return true
    } catch (e) { banner((e as Error).message); return false }
  })
  chain = next.then((ok) => { if (!ok) setTimeout(refresh) })
  return next
}

// ---- the marks
export const markOf = (id: string): Mark | null => B.marks[id]?.mark || null
export function saveMark(row: Row, mark: Mark | null, note = '') {
  if (mark) B.marks[row.id] = { mark, frame: row.file, ...(mark === 'words' ? { note } : {}) }
  else delete B.marks[row.id]
  return call('PUT', '/mark', { scene: row.id, mark, note })
}
export async function pickFrame(id: string, name: string) {
  await flushSave()
  const ok = await call('POST', '/pick', { scene: id, file: name })
  if (ok) await reloadProject()
  return ok
}
export const closeOffer = (id: string) => call('DELETE', `/offers/${encodeURIComponent(id)}`)

export const counts = computed(() => {
  const c = { keep: 0, redraw: 0, words: 0, drop: 0 }
  for (const m of Object.values(B.marks)) c[m.mark]++
  return c
})
export const openOffers = computed(() => Object.entries(B.offers).filter(([, o]) => !o.done).map(([id]) => id))
export const toApply = computed(() => counts.value.redraw + counts.value.words + counts.value.drop)

// ---- the price
export const variants = { get: () => Math.min(3, Math.max(1, Number(localStorage.getItem('storyboard-variants')) || 3)), set: (n: number) => localStorage.setItem('storyboard-variants', String(n)) }
let costSeq = 0
// the shooting's own time at once; the other quality's and models' times (`options`) take seconds for a long video, so they
// follow, and until then the ones counted before are shown
export async function refreshCost(count: number, options = false) {
  const pid = B.pid, seq = ++costSeq
  if (!pid || !B.scenes.length) return
  B.costBusy = true
  try {
    await chain
    const c = await post<Cost>(url('/cost'), { count, options })
    if (seq !== costSeq || B.pid !== pid) return
    const was = B.cost
    if (was) {
      for (const q in c.qualities) c.qualities[q] ??= was.qualities[q] ?? null
      for (const m of c.models) m.seconds ??= was.models.find((x) => x.id === m.id)?.seconds ?? null
    }
    B.cost = c
  } catch { if (seq === costSeq) B.cost = null }
  if (seq === costSeq) B.costBusy = false
}
export async function putShooting(body: { quality?: string; video_model?: string; budget?: number }) {
  await flushSave()
  try { await api(url('/shooting'), { method: 'PUT', body }); await reloadProject(); await refresh() } catch (e) { banner((e as Error).message) }
}

// ---- «Применить»: the dropped scenes leave the storyboard, the wishes and the texts edited by hand go to the writer, the
// pictures are drawn after it (the queue is one after another)
export async function applyMarks(count: number): Promise<boolean> {
  if (B.busy) return false
  B.busy = 'apply'
  try {
    await chain
    await flushSave()
    const plan = P.proj?.plan
    if (!plan) return false
    const pid = B.pid, by = (m: Mark) => plan.scenes.filter((s) => markOf(sid(s)) === m)
    const gone = by('drop').map((s) => s.index as number)
    if (gone.length) {
      removeScenes(plan, new Set(gone))
      scheduleSave()
      await flushSave()
      await reloadProject()
    }
    const now = () => P.proj?.plan?.scenes || []
    const wishes = Object.entries(B.marks).filter(([, m]) => m.mark === 'words')
    const asked = new Set(wishes.map(([id]) => id))
    const own = dirtyScenes().filter((i) => !asked.has(sid(now()[i])))
    if (own.length) await rewrite('translate', own)
    const words: Record<string, string> = {}
    for (const [id, m] of wishes) {
      const s = now().find((x) => sid(x) === id)
      if (!s) continue
      await rewriteScene(s, 'improve', m.note || '')
      const job = rewritten[`${pid}:${id}`]?.job
      if (job) words[id] = job
    }
    const r = await post<Saved & { jobs: Job[] }>(url('/apply'), { count, words })
    S.jobs = [...S.jobs, ...r.jobs.filter((j) => !S.jobs.some((x) => x.id === j.id))]
    if (B.pid === pid) { B.marks = r.marks; B.offers = r.offers }
    return true
  } catch (e) { banner((e as Error).message); return false }
  finally { B.busy = ''; await refresh() }
}
export async function drawFrames(scenes: number[]) {
  if (B.busy) return
  B.busy = 'draw'
  try { await flushSave(); S.jobs = [...S.jobs, await post(`/api/projects/${B.pid}/frames`, { scenes })] }
  catch (e) { banner((e as Error).message) } finally { B.busy = '' }
}

// ---- the shooting: the autopilot that stopped here goes on by itself, else the ordinary «Снять ролик»
export async function shoot(): Promise<'auto' | 'render' | null> {
  if (B.busy) return null
  B.busy = 'shoot'
  try {
    await chain
    await flushSave()
    if (!B.waits) { await startRender(undefined, false); return 'render' }
    return (await resumeAuto(B.pid)) ? 'auto' : null   // what became old meanwhile is shown first
  } catch (e) { banner((e as Error).message); return null } finally { B.busy = '' }
}

// ---- the animatic
export async function makeAnimatic(): Promise<boolean> {
  if (B.animatic.state === 'ready') return true
  if (B.busy) return false
  B.busy = 'animatic'
  const pid = B.pid
  try {
    await flushSave()
    const a = await post<Animatic>(url('/animatic'))
    if (B.pid !== pid) return false
    B.animatic = a
    return a.state === 'ready'
  } catch (e) { banner((e as Error).message); return false } finally { B.busy = '' }
}
