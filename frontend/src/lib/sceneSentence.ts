// A scene as a sentence (stage 3 of the creation flow):
// Кто · Где · что происходит · Как снято, and the joint to the scene before. Every token is a field the plan already
// has - nothing is stored anew:
//   Кто        - `who` (cast numbers from 1). A several-people video: who of the heroes is in it ([] = not said, everyone;
//                «никого» does not exist there). A one-hero video: [] on a new scene = nobody (prompts.no_cast), a
//                continuation goes on with its opener's people;
//   Где        - `place` (a place of the project; a new scene only) and its words `place_en` (PUT /scenes/{i}/place with
//                words: the prompt says the place the frame is drawn in);
//   что        - `ru`: the user's words pin the scene and mark the prompt old (`ru_dirty`) until the writer puts them
//                into English - only by a button («Обновить промт»), or by itself before «Снять» (startRender);
//   Как снято  - `framing` (wide / medium / close), `camera` (prompts.CAMERAS), `seconds` (5 / 10 / 15 where the
//                scene's model shoots that; a clip's scenes take their time from the song);
//   the joint  - `kind` (new / continue) and `from` (which earlier scene a continuation starts from).
// Who, where and how are template words: the server's check.plan writes the prompt again from them on the save, with no
// writer (app/planner/prompts.py).
import { P, projectCall, scheduleSave } from './project'
import { S } from './store'
import { fromOf, openerOf } from './board'
import { CAMERAS, FRAMINGS } from './consts'
import { t } from '../i18n'
import type { Plan, Scene } from './types'

export const heroLabel = (p: Plan, i: number) => {
  const c = (p.cast || [])[i] || {}
  return c.name || ((p.cast || []).length > 1 ? t('board.cast.heroN', { n: i + 1 }) : c.gender === 'female' ? t('board.look.heroine') : t('board.look.hero'))
}
export const heroPic = (p: Plan, i: number) => {
  const c = (p.cast || [])[i], pid = P.proj?.id
  if (!c || !pid) return null
  const f = c.face || c.photo
  return f ? `/api/projects/${pid}/files/${encodeURIComponent(f)}` : c.from_photo && P.proj?.settings.photo ? `/api/projects/${pid}/photo` : null
}

// ---- Кто
export type Who = { list: number[]; editable: boolean; own: boolean; from: number | null; everyone: boolean }
export function whoOf(p: Plan, s: Scene): Who {
  const op = openerOf(p, s), own = s.who || []
  if (p.mode === 'none') return { list: [], editable: false, own: false, from: null, everyone: false }
  if (p.mode === 'several') {
    const list = own.length ? own : s.kind === 'new' ? [] : (op || {}).who || []
    return { list: list.length ? list : (p.cast || []).map((_: unknown, k: number) => k + 1), editable: true, own: !!own.length, from: op && op !== s ? op.index : null, everyone: !list.length }
  }
  // one hero: nobody only where the scene (or its opener) says []
  const src = s.kind === 'new' ? s : op || s
  const nobody = Array.isArray(src.who) && !src.who.length
  return { list: nobody || !(p.cast || []).length ? [] : [1], editable: s.kind === 'new', own: s.kind === 'new', from: s.kind === 'new' ? null : op?.index ?? null, everyone: false }
}
export function toggleWho(p: Plan, s: Scene, n: number) {
  const w = whoOf(p, s)
  if (p.mode === 'several') {
    const cur = new Set<number>(w.everyone ? [] : w.list)
    if (cur.has(n)) cur.delete(n); else cur.add(n)
    s.who = [...cur].sort((a, b) => a - b)
  } else s.who = w.list.includes(n) ? [] : [n]
  scheduleSave()
}
export function nobody(s: Scene) { s.who = []; scheduleSave() }

// ---- Где
export const placesOf = (p: Plan) => (p.places_off ? [] : (p.places || [])) as Record<string, any>[]
export function placeOf(p: Plan, s: Scene) {
  const src = s.kind === 'new' ? s : openerOf(p, s) || s
  return { place: placesOf(p).find((x) => x.id === src.place) || null, words: (src.place_en || '') as string, own: s.kind === 'new', from: s.kind === 'new' ? null : src.index ?? null }
}
export const setPlace = (s: Scene, id: string | null) => projectCall('PUT', `/scenes/${s.index}/place`, { place: id, words: true })

// ---- Как снято
export const FRAMING_IDS = Object.keys(FRAMINGS)
export const CAMERA_IDS = Object.keys(CAMERAS)
export const LENS = [5, 10, 15]
const modelOf = (p: Plan, s: Scene) => {
  const op = openerOf(p, s) || s
  return (S.cfg?.video_models || []).find((x) => x.id === (op.model || P.proj?.settings.video_model || 'h3'))
}
export const lensOf = (p: Plan, s: Scene) => (p.clip ? [] : LENS.filter((x) => x <= (modelOf(p, s)?.max_seconds || 5)))
export const secsOf = (s: Scene) => Number(s.seconds) || (Number(s.end) - Number(s.start)) || 5
export function howText(s: Scene) {
  const f = FRAMINGS[s.framing] || FRAMINGS.medium, c = CAMERAS[s.camera] || CAMERAS.static
  return t('scn.howLine', { f, c: c.toLowerCase() })
}
export function setHow(p: Plan, s: Scene, k: 'framing' | 'camera' | 'seconds', v: string | number) {
  if (k === 'seconds') { if (v === 5 && !p.scene_seconds) delete s.seconds; else s.seconds = v }
  else s[k] = v
  scheduleSave()
}

// ---- что происходит: the user's words pin the scene, the prompt waits for the writer (a button)
export function setWhat(s: Scene, v: string) {
  v = v.replace(/\s+/g, ' ').trim()
  if (!v || v === (s.ru || '').trim()) return false
  Object.assign(s, { ru: v, ru_dirty: true, source: 'user', locked: true })
  scheduleSave()
  return true
}

// ---- the joint: «продолжает сцену N» / «начинается заново»
export const jointOf = (p: Plan, s: Scene) => (s.index === 0 ? null : s.kind === 'continue' ? { from: (fromOf(p, s)?.index ?? s.index - 1) + 1 } : { from: 0 })
export function setStart(s: Scene, kind: 'new' | 'continue') {
  s.kind = kind
  if (kind === 'new') delete s.from
  scheduleSave()
}
