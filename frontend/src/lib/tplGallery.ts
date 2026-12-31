// «Витрина холстов» (components/graph/TemplatesModal.vue): what the gallery reads of a template beyond its graph -
// the server's gallery fields (app/graph_io.py gallery(), app/graph_templates/meta/gallery.json), the GPU time on this
// card, and the graph drawn as a small diagram: layers left to right (the longest path from the inputs), each node a
// dot in its ribbon step's colour (lib/flow.ts), the links as curves.
import { reactive } from 'vue'
import { STEP_COLOR, nodeStep } from './flow'
import { S, defaultVideo, videoModel } from './store'
import type { Tpl } from './templates'

export type TagId = 'story' | 'clip' | 'photo' | 'outfit' | 'beat' | 'series' | 'craft' | 'v2v'
export const TAG_ORDER: TagId[] = ['story', 'clip', 'photo', 'outfit', 'beat', 'series', 'craft', 'v2v']

export interface GalleryTpl extends Tpl {
  order?: number
  mini?: { type: string; n: number }[][]
  needs?: string[]; sample?: string[]
  tags?: TagId[]; cover?: string; purpose?: string; steps?: string[]
  scenes?: number; seconds?: number; pictures?: number; writer?: boolean; story_seconds?: number
  models?: string[]; size?: number
  shelf?: 'graph' | 'piece' | 'hidden'
  attach?: { node: string; type: string; with?: string[] } | null   // a piece: the stand-in the selected node takes the place of
}

// which templates a shelf shows: the user's own are on both and never hidden
export const onShelf = (tp: GalleryTpl, shelf: 'graph' | 'piece') => tp.own || (tp.shelf || 'graph') === shelf

// the cover: a home idea's poster and loop (app/ideas.py; private media may be missing - the card falls back to the diagram)
export const coverOf = (tp: GalleryTpl) => {
  const m = /^idea:([a-z0-9-]+)$/.exec(tp.cover || '')
  return m ? { poster: `/api/ideas/${m[1]}/poster`, video: `/api/ideas/${m[1]}/video` } : null
}

// the models a card names: the video model the canvas will shoot with (the home's pick or the default), then the
// template's picture models and Ref2VA
const PICTURE_NAMES: Record<string, string> = { krea2: 'Krea 2', moss: 'MOSS Image', flux2: 'FLUX.2 Klein', flux3: 'FLUX.3 Klein', ref2va: 'Ref2VA' }
export function modelsOf(tp: GalleryTpl, video?: string) {
  const out: { id: string; name: string; color: string }[] = []
  const vid = video || defaultVideo()
  if ((tp.scenes || 0) > 0 || tp.writer) { const m = videoModel(vid); out.push({ id: vid, name: m?.short || vid.toUpperCase(), color: m?.color || 'var(--accent)' }) }
  for (const id of tp.models || []) out.push({ id, name: PICTURE_NAMES[id] || id, color: id === 'flux2' || id === 'flux3' ? '#38bdf8' : id === 'ref2va' ? '#f472b6' : '#facc15' })
  return out
}

const PICTURE_S = 30   // one picture (Krea 2 int8 / FLUX.2 Klein) on a 4080, warm: the server keeps no measured time for it
// GPU time of a draft on this card: scenes × their seconds × the model's speed (/api/config video_models[].speed, seconds
// of work per second of video) + pictures. A writer's template: its asked length, or per scene when the writer decides.
export function gpuTime(tp: GalleryTpl, video?: string): { total: number; perScene: boolean } | null {
  const sp = videoModel(video || defaultVideo())?.speed?.draft
  if (!sp) return null
  let secs = (tp.seconds || 0) * sp + (tp.pictures || 0) * PICTURE_S
  if (tp.writer) {
    if (tp.story_seconds) secs += tp.story_seconds * sp
    else if (!tp.scenes) return { total: 5 * sp, perScene: true }
  }
  return secs > 0 ? { total: secs, perScene: false } : null
}
export const gpuName = () => S.cfg?.gpu || ''

// ---------- the diagram ----------
export interface Dot { id: string; type: string; x: number; y: number; r: number; color: string; title: string }
export interface Diagram { view: string; dots: Dot[]; links: string[]; w: number; h: number }
const colorOf = (type: string, data?: any) => { const s = type === 'scene' ? 'shoot' : nodeStep(type, data); return s ? STEP_COLOR[s] : '#8a8a9b' }

export function diagram(tp: { nodes: any[]; edges: any[] }, W = 320, H = 200, pad = 22): Diagram {
  const ns = (tp.nodes || []).filter((n) => n && n.type !== 'note' && n.type !== 'group' && n.id != null)
  const ids = new Set(ns.map((n) => n.id))
  const ins: Record<string, string[]> = Object.fromEntries(ns.map((n) => [n.id, []]))
  for (const e of tp.edges || []) if (ids.has(e.source) && ids.has(e.target) && e.source !== e.target) ins[e.target].push(e.source)
  const depth: Record<string, number> = {}
  const dep = (i: string, seen: Set<string>): number => {
    if (i in depth) return depth[i]
    if (seen.has(i)) return 0   // a loop: never in a canvas, a hand-made file may have one
    seen.add(i)
    depth[i] = 1 + Math.max(-1, ...ins[i].map((s) => dep(s, seen)))
    seen.delete(i)
    return depth[i]
  }
  ns.forEach((n) => dep(n.id, new Set()))
  const cols: any[][] = []
  for (const n of [...ns].sort((a, b) => (a.position?.y || 0) - (b.position?.y || 0) || (a.position?.x || 0) - (b.position?.x || 0)))
    (cols[depth[n.id]] ||= []).push(n)
  const layers = cols.filter(Boolean)
  const nc = Math.max(1, layers.length), dx = nc > 1 ? (W - 2 * pad) / (nc - 1) : 0
  const at: Record<string, Dot> = {}
  layers.forEach((col, ci) => {
    const dy = (H - 2 * pad) / Math.max(1, col.length)
    col.forEach((n: any, ri: number) => {
      const r = n.type === 'scene' ? 7 : n.type === 'output' ? 6.5 : ['writer', 'clip_writer', 'pool_writer', 'screenplay', 'series'].includes(n.type) ? 7.5 : 5
      at[n.id] = { id: n.id, type: n.type, x: nc > 1 ? pad + ci * dx : W / 2, y: pad + dy * (ri + 0.5), r, color: colorOf(n.type, n.data), title: n.data?.title || '' }
    })
  })
  const links = (tp.edges || []).filter((e) => at[e.source] && at[e.target] && e.source !== e.target).map((e) => {
    const a = at[e.source], b = at[e.target], k = Math.max(10, (b.x - a.x) / 2)
    return `M${a.x.toFixed(1)} ${a.y.toFixed(1)} C${(a.x + k).toFixed(1)} ${a.y.toFixed(1)} ${(b.x - k).toFixed(1)} ${b.y.toFixed(1)} ${b.x.toFixed(1)} ${b.y.toFixed(1)}`
  })
  return { view: `0 0 ${W} ${H}`, dots: Object.values(at), links, w: W, h: H }
}

// the step colour most of a template's nodes have: the cover's glow
export function tint(tp: { nodes: any[] }) {
  const c: Record<string, number> = {}
  for (const n of tp.nodes || []) if (n.type !== 'note' && n.type !== 'group') { const k = colorOf(n.type, n.data); c[k] = (c[k] || 0) + (n.type === 'scene' ? 0.6 : 1) }
  return Object.entries(c).sort((a, b) => b[1] - a[1])[0]?.[0] || '#a855f7'
}

// covers whose file is missing (the ideas' media are private): shared by every card, so each misses once
export const brokenCovers = reactive(new Set<string>())
