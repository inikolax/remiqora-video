// «Просмотр»: the marks and notes of a video (app/review.py, its own review.json), what a reshoot of the marked scenes
// takes, and the reshoot itself - by the same calls as «Новый дубль» and «Снять ролик». The takes are the board's
// (lib/board.ts takesOf / pickTake), «убрать» is the montage's `off` list.
import { computed, reactive } from 'vue'
import { api, post } from './api'
import { playKey, rawTake, shotPng, takesOf, type Take } from './board'
import { P, dirtyScenes, flushSave, reloadProject, scheduleSave, startRender } from './project'
import { S, banner } from './store'
import type { Scene } from './types'

export type Mark = 'keep' | 'redo'
export type State = Mark | 'drop' | null
export interface SavedMark { mark: Mark; seed: number; key: string | null }
export interface Note { id: string; scene: string; seed: number; t: number; text: string; at: number }
export interface Cost { seconds: number; shoot: number[]; marked: number[]; follow: number[]; other: number[] }

export const R = reactive({
  pid: '',
  marks: {} as Record<string, SavedMark>,
  notes: [] as Note[],
  cost: null as Cost | null,
  costBusy: false,
  starting: false,
})

export const sid = (s: Scene): string => s.id || `#${s.index}`
const url = (path: string) => `/api/projects/${R.pid}/review${path}`
type Saved = { scenes: Record<string, SavedMark>; notes: Note[] }
function adopt(pid: string, d: Saved) {
  if (R.pid !== pid) return
  R.marks = d.scenes
  R.notes = d.notes
}
export async function loadReview(pid: string) {
  if (R.pid !== pid) Object.assign(R, { pid, marks: {}, notes: [], cost: null, costBusy: false, starting: false })
  adopt(pid, await api<Saved>(`/api/projects/${pid}/review`))
}

// saves go one after another: two quick keys must not land out of order
let chain: Promise<unknown> = Promise.resolve()
function send(run: () => Promise<void>): Promise<void> {
  const next = chain.then(run).catch((e) => { banner((e as Error).message) })
  chain = next
  return next
}
const call = (method: string, path: string, body?: unknown) => {
  const pid = R.pid, u = url(path)
  return send(async () => adopt(pid, await api<Saved>(u, { method, body })))
}

// ---- takes and marks
export const dropped = (s: Scene): boolean => (((P.proj as any)?.edit?.off || []) as string[]).includes(sid(s))
export const isShot = (tk?: Take): boolean => !!tk && ((tk.cached && !!tk.key) || !!(tk.raw_cached && tk.raw))
export const takeKey = (tk?: Take): string | null => (!tk ? null : tk.cached && tk.key ? tk.key : tk.raw_cached && tk.raw ? tk.raw : null)
export const takeOf = (s: Scene, seed: number): Take | undefined => takesOf(s).find((x) => x.seed === seed)
// a mark is about one picture: the chosen take as it was marked (a scene shot again is «not seen»)
export function markOf(s: Scene): Mark | null {
  const m = R.marks[sid(s)]
  return m && m.seed === s.seed && m.key === (playKey(s) || null) ? m.mark : null
}
export const stateOf = (s: Scene): State => (dropped(s) ? 'drop' : markOf(s))

// the file a take plays; a scene changed since it was shot: the last render's shot of it («старая версия»)
export function videoOf(s: Scene, seed: number): { src: string; poster: string; old: boolean } | null {
  const proj = P.proj
  if (!proj) return null
  const file = (p: string) => `/api/projects/${proj.id}/files/${p}`
  const key = takeKey(takeOf(s, seed))
  if (key) return { src: file(`scenes/${key}.mp4`), poster: file(`scenes/${key}.png`), old: false }
  if (seed !== s.seed || playKey(s) || rawTake(s)) return null
  const shot = (proj.renders || {})[proj.settings.quality]?.shots?.find((x: any) => x.id && x.id === s.id)
  return shot?.file ? { src: file(shot.file), poster: shotPng(s.index) || '', old: true } : null
}

export function saveMark(s: Scene, mark: Mark | null) {
  const id = sid(s), seed = s.seed as number, key = playKey(s) || null
  if (mark) R.marks[id] = { mark, seed, key }
  else delete R.marks[id]
  return call('PUT', '/mark', { scene: id, mark, seed, key })
}
export function saveDrop(s: Scene, drop: boolean): Promise<void> {
  const pid = R.pid, id = sid(s)
  return send(async () => {
    await flushSave()
    const r = await api<{ edit: unknown }>(url('/drop'), { method: 'PUT', body: { scene: id, drop } })
    // shown at once; the reload brings the project's new `updated` with it
    if (P.proj?.id === pid) { (P.proj as any).edit = r.edit ?? undefined; await reloadProject() }
  })
}

export const notesOf = (s: Scene): Note[] => R.notes.filter((n) => n.scene === sid(s)).sort((a, b) => a.t - b.t)
export const addNote = (s: Scene, seed: number, at: number, text: string) => call('POST', '/notes', { scene: sid(s), seed, t: Math.max(0, at), text })
export const removeNote = (n: Note) => call('DELETE', `/notes/${n.id}`)

// ---- the reshoot
export const redoScenes = computed(() => (P.proj?.plan?.scenes || []).filter((s) => stateOf(s) === 'redo'))
let costSeq = 0
export async function refreshCost() {
  const pid = R.pid, seq = ++costSeq, scenes = redoScenes.value.map(sid)
  if (!pid || !scenes.length) { R.cost = null; R.costBusy = false; return }
  R.costBusy = true
  try {
    const c = await post<Cost>(url('/cost'), { scenes })
    if (seq === costSeq) R.cost = c
  } catch { if (seq === costSeq) R.cost = null }
  if (seq === costSeq) R.costBusy = false
}

// «Переснять отмеченные»: a new take for every marked scene that has a shot («Новый дубль»), then «Снять ролик». When
// the shooting can't start, the takes chosen before are put back.
export async function reshoot(): Promise<boolean> {
  const pid = R.pid, marked = redoScenes.value.slice()
  if (!marked.length || R.starting) return false
  R.starting = true
  const before = marked.filter((s) => isShot(takeOf(s, s.seed as number)))
    .map((s) => ({ id: sid(s), index: s.index as number, seed: s.seed as number, takes: takesOf(s).map((x) => x.seed) }))
  try {
    await chain
    await flushSave()
    for (const b of before) await post(`/api/projects/${pid}/scenes/${b.index}/retake`)
    await reloadProject()
    if (dirtyScenes().length) await startRender()   // edited texts go into their prompts first, then the shooting
    else S.jobs = [...S.jobs, await post(`/api/projects/${pid}/render`, { quality: null })]
    return true
  } catch (e) {
    banner((e as Error).message)
    if (P.proj?.id === pid) {
      await reloadProject()
      for (const b of before) {
        const s = P.proj.plan?.scenes.find((x) => sid(x) === b.id)
        if (s && !isShot(takeOf(s, s.seed as number))) { s.seed = b.seed; s.takes = b.takes; scheduleSave() }
      }
      await flushSave()
    }
    return false
  } finally { R.starting = false }
}
