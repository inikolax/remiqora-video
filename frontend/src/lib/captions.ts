// «Слова на экране» in the montage: the edits of the captions (ED.captions, saved and undone with the montage), the
// song's words «Из песни», and the pictures of the text. The pictures are drawn by the server with the same libass that
// burns them into the video (app/captions.py sprites), so the player shows exactly what «Собрать ролик» makes.
import { reactive } from 'vue'
import { CUE, ED, touch, uid, type Cue } from './edit'
import { api } from './api'

export const MIN_CUE = 0.2
export interface StyleInfo { id: string; font: string; color: string; accent: string; missing: boolean }
export interface Source { song: string | null; name: string | null; items: Cue[]; hdr: boolean; reason: 'no_track' | 'not_song' | 'no_words' | 'none_here' | null }

export const CAP = reactive({
  styles: [] as StyleInfo[],
  problem: null as string | null,                    // this ffmpeg can't draw captions
  source: null as Source | null,
  error: '',                                         // the preview could not be drawn
})

const round = (x: number) => Math.round(x * 100) / 100
export const cueOf = (sel: string | null) => (sel?.startsWith(CUE) ? ED.captions.items.find((c) => CUE + c.id === sel) || null : null)
export const cueAt = (t: number) => ED.captions.items.find((c) => t >= c.start - 1e-6 && t < c.end - 1e-6) || null
// the sung word at t, as app/captions.py states() burns it: the last word that has started
export function wordAt(c: Cue, t: number): number {
  if (!ED.captions.karaoke || !c.t) return -1
  let hl = -1
  c.t.forEach(([a], i) => { if (Math.max(c.start, Math.min(c.end, a)) <= t + 1e-6) hl = i })
  return hl
}
export const tokens = (text: string) => text.split(/\s+/).filter(Boolean)
const norm = (w: string) => w.toLowerCase().replace(/ё/g, 'е').replace(/[^\p{L}\p{N}]/gu, '') || w

// The word times of a text the user changed: words left as they were keep theirs (longest common run), the others
// share the time between their neighbours by their length; a text rewritten word for word keeps the times in order
function retime(c: Cue, text: string): Pick<Cue, 't' | 'low'> {
  if (!c.t) return {}
  const a = tokens(c.text).map(norm), b = tokens(text), nb = b.map(norm)
  const L = Array.from({ length: a.length + 1 }, () => new Array<number>(nb.length + 1).fill(0))
  for (let i = a.length - 1; i >= 0; i--) for (let j = nb.length - 1; j >= 0; j--) L[i][j] = a[i] === nb[j] ? L[i + 1][j + 1] + 1 : Math.max(L[i + 1][j], L[i][j + 1])
  const from: (number | null)[] = nb.map(() => null)
  for (let i = 0, j = 0; i < a.length && j < nb.length;) {
    if (a[i] === nb[j]) { from[j] = i; i++; j++ } else if (L[i + 1][j] >= L[i][j + 1]) i++; else j++
  }
  if (a.length === nb.length) from.forEach((x, j) => { if (x === null) from[j] = j })
  const t: ([number, number] | null)[] = from.map((i) => (i === null ? null : [...c.t![i]] as [number, number]))
  for (let j = 0; j < t.length;) {
    if (t[j]) { j++; continue }
    let k = j
    while (k < t.length && !t[k]) k++
    let lo = j ? t[j - 1]![1] : c.start, hi = k < t.length ? t[k]![0] : c.end
    // no gap between the neighbours: the new words take the second half of the one before
    if (hi - lo < 0.04 * (k - j) && j) { lo = (t[j - 1]![0] + t[j - 1]![1]) / 2; t[j - 1]![1] = lo }
    const len = b.slice(j, k).reduce((n, w) => n + w.length, 0) || 1
    for (let i = j; i < k; i++) { const e = lo + (Math.max(hi, lo) - lo) * b.slice(j, i + 1).reduce((n, w) => n + w.length, 0) / len; t[i] = [round(i === j ? lo : t[i - 1]![1]), round(e)] }
    j = k
  }
  // a word the user has typed himself is not «heard badly» any more
  const low = (c.low || []).map((i) => from.findIndex((x, j) => x === i && b[j] === tokens(c.text)[i])).filter((j) => j >= 0)
  return { t: t as [number, number][], low: low.length ? low : undefined }
}

export function setText(c: Cue, text: string) {
  const clean = text.split('\n').map((l) => l.trim().replace(/\s+/g, ' ')).filter(Boolean).join('\n').slice(0, 300)
  if (!clean) return removeCue(c)
  if (clean === c.text) return
  Object.assign(c, { t: undefined, low: undefined }, retime(c, clean), { text: clean })
  touch(300)
}

// the room a caption can move in: from the end of the one before to the start of the one after
export function bounds(c: Cue): [number, number] {
  const k = ED.captions.items.indexOf(c)
  return [ED.captions.items[k - 1]?.end ?? 0, ED.captions.items[k + 1]?.start ?? Math.max(ED.duration, c.end)]
}
const fitWords = (c: Cue) => { if (c.t) c.t = c.t.map(([a, b]) => [round(Math.min(c.end, Math.max(c.start, a))), round(Math.min(c.end, Math.max(c.start, b)))]) }
export function moveCue(c: Cue, start: number, words = c.t) {
  const [lo, hi] = bounds(c), len = c.end - c.start
  const to = round(Math.max(lo, Math.min(hi - len, start))), d = to - c.start
  c.start = to
  c.end = round(to + len)
  if (words) c.t = words.map(([a, b]) => [round(a + d), round(b + d)])
}
export function trimCue(c: Cue, side: 'start' | 'end', v: number) {
  const [lo, hi] = bounds(c)
  if (side === 'start') c.start = round(Math.max(lo, Math.min(c.end - MIN_CUE, v)))
  else c.end = round(Math.min(hi, Math.max(c.start + MIN_CUE, v)))
  fitWords(c)
}

export function removeCue(c: Cue) {
  ED.captions.items.splice(ED.captions.items.indexOf(c), 1)
  if (ED.sel === CUE + c.id) ED.sel = null
  touch(100)
}
// a new line at the playhead, in the free place there (up to 2 s); null: no video yet, or a caption stands there
export function addCue(text: string): Cue | null {
  const items = ED.captions.items
  const at = round(Math.max(0, Math.min(ED.t, ED.duration - MIN_CUE)))
  const next = items.find((c) => c.start >= at - 1e-6)
  if (ED.duration < MIN_CUE || cueAt(at) || (next && next.start - at < MIN_CUE)) return null
  const c: Cue = { id: uid(), start: at, end: round(Math.min(at + 2, next?.start ?? ED.duration)), text }
  if (!items.length) ED.captions.on = true
  items.push(c)
  items.sort((x, y) => x.start - y.start)
  ED.sel = CUE + c.id
  touch(100)
  return c
}
// in two at the playhead: by the word times, else the words shared as the time is
export function splitCue(c: Cue): boolean {
  const at = round(ED.t), words = tokens(c.text)
  if (words.length < 2 || at - c.start < MIN_CUE || c.end - at < MIN_CUE) return false
  let n = c.t ? c.t.filter(([a]) => a < at - 0.05).length : Math.round(words.length * (at - c.start) / (c.end - c.start))
  n = Math.max(1, Math.min(words.length - 1, n))
  const low = c.low || []
  const b: Cue = { id: uid(), start: at, end: c.end, text: words.slice(n).join(' '), ...(c.t ? { t: c.t.slice(n) } : {}), low: low.filter((i) => i >= n).map((i) => i - n) }
  Object.assign(c, { end: at, text: words.slice(0, n).join(' '), ...(c.t ? { t: c.t.slice(0, n) } : {}), low: low.filter((i) => i < n) })
  fitWords(c)
  fitWords(b)
  ED.captions.items.splice(ED.captions.items.indexOf(c) + 1, 0, b)
  ED.sel = CUE + b.id
  touch(100)
  return true
}
export function mergeCue(c: Cue): boolean {
  const k = ED.captions.items.indexOf(c), n = ED.captions.items[k + 1]
  if (!n) return false
  const words = tokens(c.text).length
  const low = [...(c.low || []), ...(n.low || []).map((i) => i + words)]
  Object.assign(c, { end: n.end, text: `${c.text} ${n.text}`.slice(0, 300), t: c.t && n.t ? [...c.t, ...n.t] : undefined, low: low.length ? low : undefined })
  ED.captions.items.splice(k + 1, 1)
  touch(100)
  return true
}

// ---- the server ----
const where = () => (ED.node ? `node=${encodeURIComponent(ED.node)}` : '')
export const srtUrl = () => `/api/projects/${ED.id}/captions.srt?${where()}`
export async function loadStyles() {
  const r = await api<{ styles: StyleInfo[]; problem: string | null }>('/api/captions/info')
  CAP.styles = r.styles
  CAP.problem = r.problem
}
export async function loadSource() {
  const v = ED.view
  if (!v) return
  const id = ED.id, node = ED.node
  const r = await api<Source>(`/api/projects/${id}/captions/source?duration=${ED.duration}&width=${v.width}&height=${v.height}&${where()}`)
  if (ED.id === id && ED.node === node) CAP.source = r
}
export function takeSource() {
  if (!CAP.source?.items.length) return
  ED.captions.items = CAP.source.items.map((c) => JSON.parse(JSON.stringify(c)))
  ED.captions.on = true
  ED.sel = null
  touch(100)
}

// ---- the pictures of the text ----
export interface Look { style: string; pos: string; size: number; color: string; accent: string; text: string; hl: number }
export interface Sprite { x: number; y: number; w: number; h: number; url: string }
export const lookOf = (text: string, hl: number, style = ED.captions.style): Look =>
  ({ style, pos: ED.captions.pos, size: ED.captions.size, color: ED.captions.color, accent: ED.captions.accent, text, hl })
export const spriteKey = (l: Look) => `${ED.view?.width}x${ED.view?.height}|${JSON.stringify(l)}`
export const SPRITES = reactive(new Map<string, Sprite | null>())
const asked = new Set<string>()
let queue: Look[] = [], running = false
export function need(looks: Look[]) {
  for (const l of looks) {
    const k = spriteKey(l)
    if (!SPRITES.has(k) && !asked.has(k)) { asked.add(k); queue.push(l) }
  }
  if (!running && queue.length) void pump()
}
async function pump() {
  running = true
  await Promise.resolve()   // the rest of this tick's states go in the same request
  while (queue.length && ED.view) {
    const batch = queue.splice(-24), w = ED.view.width, h = ED.view.height
    const keys = batch.map(spriteKey)
    try {
      const r = await api<{ sprites: (Sprite | null)[] }>('/api/captions/sprites', { method: 'POST', body: { width: w, height: h, states: batch } })
      r.sprites.forEach((s, i) => SPRITES.set(keys[i], s))
      CAP.error = ''
    } catch (e) { CAP.error = (e as Error).message }
    keys.forEach((k) => asked.delete(k))
    if (SPRITES.size > 500) for (const k of [...SPRITES.keys()].slice(0, 200)) SPRITES.delete(k)
  }
  running = false
}
