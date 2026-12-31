// Phase 9: a graph project being edited (#/g/<id>). The canvas works on Vue Flow's own node and edge arrays
// (GE.nodes / GE.edges); every change is saved as the server's document (graph.json: nodes with their type, edges,
// rev) a moment later. The server says what every node is (GET …/nodes/state: ready / to make / waiting / error,
// its key and files); a running job's progress lies on top of that.
import { reactive } from 'vue'
import type { Edge, Node } from '@vue-flow/core'
import { api, post } from './api'
import { S, banner } from './store'
import { t as tr } from '../i18n'
import nodesText from '../locales/nodes'
import { picKind, planAttach, portsFit, type Attach, type AttachPlan } from './tplAttach'

export interface PortSpec { type: string; multi: boolean }
export interface TypeSpec { title: string; who: string; in: Record<string, PortSpec>; out: Record<string, string> }
export interface NodeState { state: string; key: string | null; file: string | null; png: string | null; error: string | null
  refs: boolean; seconds: number; takes: { seed: number; key: string; cached: boolean }[]; start_of: string | null
  text?: string; warn?: string; alpha?: string; frame_look?: string; actor?: { name: string; look_ru: string; look_en: string; image?: string | null; v?: number; pic?: string; pic_auto?: boolean }; outfit_auto?: boolean; item?: { id: string; name: string; kind: string; kind_ru: string; desc_ru: string; desc_en: string; image: string | null }   // a hero from the library: its name and look (app/graph.state); a scene whose look is drawn by every frame and has no «старт»: the look (app/graph.frame_look_of)
  lips?: { voiced: number | null; silent: number | null; ratio?: number; mute: boolean }   // a scene drawn under a given sound: the lips' motion in voiced / silent frames
  cam_frame?: { file: string | null; drawn: boolean; model: string }   // a scene: its first frame drawn by its camera settings (app/graph.cam_frame_of)
  model?: string; ref_mode?: string; voice?: { sim: number | null; verdict: 'alike' | 'partly' | 'unlike' | null }
  checks?: { code: string; name: string; at: number; length: number; severe: boolean }[]   // a scene: its prompt with the spoken lines woven in; the face-drift warning
  checked?: Record<string, any>; judged?: 'face' | 'portrait'; variants?: number   // a scene: its checks' run (app/shotcheck.record); a picture: its variants (app/graph._draw_variants)
  note?: { frames: number; faces: number; runs: number; anchors: number; fixed: number; seconds: Record<string, number> }   // «Лица»: what it found (app/facefix.py)
  piece?: [number, number] }   // «Песня»: the piece of the song the clip takes (song time)
export interface GraphState { quality: string; width: number; height: number; auto_size: [number, number]; own_size: boolean
  rev: number; nodes: Record<string, NodeState>
  to_shoot: number; pictures: number; per_scene: number; seconds: number; make?: MakeState }
// «Сделать ролик» (app/graph_make.status): the step the next press starts with, the stops, where the last press ended
export interface MakeState { next: 'script' | 'frames' | 'shoot' | 'done' | 'none' | 'ask'; stops: { script: boolean; frames: boolean }
  stopped: 'script' | 'frames' | 'hand' | 'cancel' | 'error' | null; ask: { id: string; title: string; why: 'stale' | 'newer' | 'apart' }[]
  seconds: number | null; write: number; expand: number; frames: number }

interface GEState {
  id: string
  proj: Record<string, any> | null
  types: Record<string, TypeSpec>
  drawers: Record<string, string | null>   // every picture model -> why it can't draw now, or null (app/picture.drawers)
  nodes: Node[]
  edges: Edge[]
  rev: number
  state: GraphState | null
  sel: string | null
  saving: boolean
  sending: boolean                     // a job of this graph is on its way to the server: a second press waits
  lines: Lines                         // the links' look, kept in the graph's document ('' - never chosen: smooth)
}
// how the links are drawn: «плавные» (Vue Flow's bezier), «ступеньки» (right angles, rounded), «прямые» (straight)
export type Lines = '' | 'smooth' | 'step' | 'straight'
export const LINES = ['smooth', 'step', 'straight'] as const
// typed by hand: Vue's unwrapping of Vue Flow's node type is too deep for TypeScript
export const GE = reactive({ id: '', proj: null, types: {}, drawers: {}, nodes: [], edges: [], rev: 0, state: null, sel: null, saving: false, sending: false, lines: '' }) as unknown as GEState

// the colour of a node's header: who does the work (the status strip's colours)
export const WHO_COLOR: Record<string, string> = { h3: 'var(--accent)', writer: 'var(--ok)', ffmpeg: '#378ADD', user: 'var(--faint)', krea: '#f59e0b', v2v: '#14b8a6', facefix: '#2dd4bf', none: 'var(--rule-3)' }
// a table of labels that follows the interface's language: each key read through t() when it is read (enumerable, so
// a v-for over it works); read in a template or a computed, it changes with the switch
export function labels<K extends string>(area: string, keys: readonly K[]): Record<K, string> {
  const o = {} as Record<K, string>
  for (const k of keys) Object.defineProperty(o, k, { get: () => tr(`${area}.${k}`), enumerable: true })
  return o
}
export const WHO_NAME: Record<string, string> = labels('nodes.who', ['h3', 'writer', 'ffmpeg', 'user', 'krea', 'v2v', 'facefix'])
// one colour per data type: the port's dot, its icon, its links, the legend (styles/graph.css .ge-<type> the same).
// All of them 4.5:1 or more on the card (--panel) and the board (--bg)
export const PORT_COLOR: Record<string, string> = { text: '#a5b4fc', look: '#4ade80', image: '#f472b6', clip: '#38bdf8', video: '#60a5fa', audio: '#facc15', lora: '#c084fc', song: '#fb923c' }
export const PORT_NAME: Record<string, string> = labels('nodes.portType', ['text', 'look', 'image', 'clip', 'video', 'audio', 'lora', 'song'])
// a node's icon: one look each (lib/nodeHelp.ts says what each is for)
export const ICON: Record<string, string> = { idea: 'bulb', hero: 'user', item: 'layers', writer: 'quill', prompt: 'text', photo: 'image', footage: 'camera', picture: 'brush', scene: 'clapper', v2v: 'film', facefix: 'face',
  frame: 'crop', sound: 'volume', lora: 'sliders', join: 'merge', montage: 'cut', beat_montage: 'cut', track: 'music', music: 'mix', output: 'export', note: 'note', group: 'box', song: 'music', clip_writer: 'pen', pool_writer: 'spark', series: 'layers', screenplay: 'quill' }
// a node's ports in their rows (EditNode draws them so: an input on the left, an output on the right, row k at
// PORT_Y(k) from the node's top - the handle's middle: the header (41 px with its rule), 6 px, rows of 22 px; the same
// in «Превью» and «Компактно»). A «Картинка» by Krea 2 has no «образцы» port (FLUX.2 Klein has it)
export const PORT_HEAD = 41, PORT_PAD = 6, PORT_ROW = 22
export const PORT_Y = (k: number) => PORT_HEAD + PORT_PAD + k * PORT_ROW + PORT_ROW / 2
export function portsOf(t: string, data: Record<string, any>) {
  const spec = GE.types[t]
  return { ins: Object.entries(spec?.in || {}).filter(([p]) => !(p === 'ref' && t === 'picture' && picKind(data) !== 'flux2')), outs: Object.entries(spec?.out || {}) }
}
// folded inputs: a node shows its linked inputs and the ones it needs (REQUIRED_IN), the rest fold into one row
// «+ ещё N входов» that opens them (PORTS_OPEN, per node, not saved); while a link is dragged the inputs it may drop on
// show too (`reveal`). A node folds only when two or more inputs would go - one folded input saves no room
export const REQUIRED_IN: Record<string, string[]> = {
  scene: ['prompt'], v2v: ['clip'], facefix: ['clip'], frame: ['clip'], sound: ['clip'], join: ['clips'], montage: ['clips'],
  beat_montage: ['clips', 'track'], music: ['video', 'audio'], output: ['video'], writer: ['idea'], screenplay: ['idea'],
  clip_writer: ['song'], pool_writer: ['song'],
}
export const PORTS_OPEN = reactive(new Set<string>())
export interface PortRows { ins: [string, PortSpec][]; outs: [string, string][]; hidden: number; foldable: boolean; open: boolean }
export function portRows(id: string, t: string, data: Record<string, any>, reveal?: (port: string) => boolean): PortRows {
  const { ins, outs } = portsOf(t, data)
  const linked = new Set(GE.edges.filter((e) => e.target === id).map((e) => e.targetHandle || ''))
  const need = REQUIRED_IN[t] || []
  const keep = (p: string) => linked.has(p) || need.includes(p)
  const foldable = ins.filter(([p]) => !keep(p)).length >= 2, open = foldable && PORTS_OPEN.has(id)
  if (!foldable || open) return { ins, outs, hidden: 0, foldable, open }
  const shown = ins.filter(([p]) => keep(p) || !!reveal?.(p))
  return { ins: shown, outs, hidden: ins.length - shown.length, foldable, open }
}
// the row of an input / output as drawn (the «ещё» row comes after the inputs, so it moves no port above it)
export function portRow(id: string, t: string, data: Record<string, any>, handle: string, side: 'source' | 'target') {
  const r = portRows(id, t, data)
  return Math.max(0, (side === 'source' ? r.outs : r.ins).findIndex(([p]) => p === handle))
}
export const PORT_LABEL: Record<string, string> = labels('nodes.port', ['text', 'look', 'image', 'idea', 'cast', 'prompt', 'start', 'end', 'faces', 'lora',
  'frame', 'clip', 'clips', 'video', 'audio', 'voice', 'sound', 'ref', 'song', 'track', 'title', 'series', 'photo', 'face'])
// a node type's title in the interface's language (the server's /api/graph/types title - Russian - for a type the page
// doesn't know); ruTitle - always the Russian one: the help finds a node's card by it (HelpQ term)
export const typeTitle = (type: string): string => (type in nodesText.ru.title ? tr(`nodes.title.${type}`) : GE.types[type]?.title || type)
export const ruTitle = (type: string): string => (nodesText.ru.title as Record<string, string>)[type] || GE.types[type]?.title || type
export const MAKES = ['footage', 'picture', 'scene', 'v2v', 'facefix', 'sound', 'frame', 'join', 'montage', 'beat_montage', 'music', 'output']
// the add menu, in the order of the work: a group's key (its name: t('graph.addGroup.<key>')) and its types
export const ADD_MENU: [string, string[]][] = [
  ['writer', ['idea', 'hero', 'writer', 'series', 'screenplay', 'song', 'clip_writer', 'pool_writer']],
  ['scenes', ['prompt', 'photo', 'footage', 'item', 'picture', 'scene', 'v2v', 'facefix', 'frame', 'sound', 'lora']],
  ['video', ['join', 'montage', 'beat_montage', 'track', 'music', 'output']],
  ['canvas', ['note', 'group']],
]
// the usual next / previous steps of a node type, curated in the work's order: the add menu's «after it» / «before it» rows
export const ADD_NEXT: Record<string, string[]> = {
  scene: ['frame', 'scene', 'join', 'facefix', 'v2v'], song: ['clip_writer', 'pool_writer', 'beat_montage', 'montage'], idea: ['writer', 'screenplay', 'clip_writer', 'picture'], series: ['screenplay'],
  prompt: ['scene', 'picture'], hero: ['writer', 'screenplay', 'scene', 'picture'], photo: ['scene', 'picture', 'v2v'], footage: ['v2v', 'join', 'beat_montage', 'montage', 'facefix'], item: ['picture', 'scene'], picture: ['scene'], frame: ['scene', 'picture'],
  sound: ['scene', 'montage'], lora: ['scene', 'v2v'], v2v: ['join', 'frame', 'facefix'], facefix: ['join', 'frame'], join: ['music', 'output'],
  montage: ['output', 'music'], beat_montage: ['output'], track: ['music', 'montage'], music: ['output'],
}
export const ADD_PREV: Record<string, string[]> = {
  scene: ['prompt', 'photo', 'picture', 'lora', 'sound'], picture: ['prompt', 'photo', 'item'], v2v: ['scene', 'footage', 'prompt', 'lora'], facefix: ['scene', 'footage'], frame: ['scene', 'footage'],
  sound: ['scene', 'footage'], join: ['scene', 'v2v', 'facefix', 'footage'], montage: ['scene', 'footage', 'track'], beat_montage: ['song', 'footage'], music: ['join', 'track'],
  output: ['join', 'montage', 'music', 'beat_montage'], writer: ['idea', 'hero'], screenplay: ['idea', 'hero', 'series'], clip_writer: ['song', 'idea', 'hero'], pool_writer: ['song', 'idea', 'hero'],
}
// the port types a node type takes / gives (unique)
export const portTypes = (ty: string, dir: 'in' | 'out'): string[] => {
  const sp = GE.types[ty]
  return [...new Set(dir === 'in' ? Object.values(sp?.in || {}).map((p) => p.type) : Object.values(sp?.out || {}))]
}
// can two node types link at all: an output of one is the type of an input of the other
export function canMeet(a: string, b: string): boolean {
  const ai = portTypes(a, 'in'), ao = portTypes(a, 'out'), bi = portTypes(b, 'in'), bo = portTypes(b, 'out')
  return ao.some((x) => bi.includes(x)) || bo.some((x) => ai.includes(x))
}

export const uid = () => Math.random().toString(16).slice(2, 10)
export const rseed = () => 1 + Math.floor(Math.random() * 2147483646)
// a scene's length: its own `seconds` (3-15), 5 when it says nothing; a prompt's - of the first scene it feeds. A clip's
// scene (`cut`, made by «Сценарист клипа»: app/graph.seconds_of) is as long as its bars, fractions too
export const SCENE_S = [3, 15] as const
export const secondsOf = (n: Node | null) => {
  const d = (n?.data as any) || {}, v = Number(d.seconds)
  if (d.cut && v > 0) return Math.min(SCENE_S[1], Math.max(0.5, v))
  return v >= SCENE_S[0] && v <= SCENE_S[1] ? Math.round(v) : 5
}
export function feedSeconds(id: string) {
  const e = GE.edges.find((x) => x.source === id && x.targetHandle === 'prompt')
  return e ? secondsOf(nodeOf(e.target)) : 5
}
// who may speak in a prompt (app/planner/prompts.py speakers_in): the storyboard's names, else "The woman", "The man"
export function speakersIn(text: string): string[] {
  const out: string[] = []
  for (const m of (text || '').matchAll(/\b(The (?:heroine|hero|main character)|Character \d+)\b/g)) if (!out.includes(m[1])) out.push(m[1])
  if (!out.length) for (const m of (text || '').matchAll(/\b(?:an?|the)\s+(?:[\w-]+\s+){0,3}?(woman|man|lady|person)\b/gi)) { const w = 'The ' + m[1].toLowerCase(); if (!out.includes(w)) out.push(w) }
  return out
}
export const fileUrl = (f: string | null | undefined) => (!f ? null : f.startsWith('/api/') ? f : f.startsWith('@') ? `/api/projects/${f.slice(1).replace('/', '/files/')}` : `/api/projects/${GE.id}/files/${f}`)
// every picture on the canvas, left to right then top to bottom, for the zoom window's ← →: photos and heroes, drawn
// pictures and frames, the scenes' (and remakes') shown frame; the label is the node's title
export function graphPics(): { src: string; label: string }[] {
  const out: { src: string; label: string }[] = []
  const nodes = [...GE.nodes].sort((a, b) => a.position.x - b.position.x || a.position.y - b.position.y)
  for (const n of nodes) {
    const t = tOf(n), d = n.data as any, s = GE.state?.nodes[n.id] as any
    const f = t === 'photo' ? d.file : t === 'hero' ? d.photo : t === 'item' ? s?.item?.image : s?.state !== 'ready' ? null
      : t === 'picture' || t === 'frame' ? s.file : ['footage', 'scene', 'v2v', 'facefix'].includes(t) ? s.png : null
    const src = fileUrl(f)
    if (src && !out.some((x) => x.src === src)) out.push({ src, label: d.title || typeTitle(t) })
  }
  return out
}
export const nodeOf = (id: string | null) => (id ? GE.nodes.find((n) => n.id === id) || null : null)
export const tOf = (n: Node) => (n.data as any).t as string
export const live = () => S.jobs.find((j) => (j.kind === 'graph' || j.kind === 'graph-llm') && (j.status === 'running' || j.status === 'queued') && j.params?.project === GE.id)

// the server's document <-> Vue Flow's arrays
function toFlow(doc: { nodes: any[]; edges: any[]; rev: number; view?: any }) {
  GE.nodes = doc.nodes.map((n) => ({ id: n.id, type: n.type === 'group' ? 'ggroup' : 'gnode', position: n.position, data: { ...n.data, t: n.type },
    zIndex: n.type === 'group' ? -1 : undefined, draggable: true }))
  // a Krea 2 «Картинка» has no «образцы» (an older graph may still link a picture there: the server never read it)
  const krea = new Set(doc.nodes.filter((n) => n.type === 'picture' && picKind(n.data) !== 'flux2').map((n) => n.id))
  GE.edges = doc.edges.filter((e) => !(e.targetHandle === 'ref' && krea.has(e.target))).map(edgeFlow)
  GE.rev = doc.rev
  GE.lines = (LINES as readonly string[]).includes(doc.view?.lines) ? doc.view.lines : ''
  saved = body()
}
export function edgeFlow(e: any): Edge {
  const s = doc_type(e.source), type = s ? GE.types[s]?.out[e.sourceHandle] : ''
  return { id: e.id, source: e.source, sourceHandle: e.sourceHandle, target: e.target, targetHandle: e.targetHandle, class: `ge-${type || 'x'}`, data: { type } }
}
function doc_type(id: string) { const n = nodeOf(id); return n ? tOf(n) : null }
// the graph as saved, without its rev: what the undo steps hold
const body = () => { const { rev: _rev, ...d } = toDoc(); return JSON.stringify(d) }
function toDoc() {
  return {
    rev: GE.rev,
    nodes: GE.nodes.map((n) => { const { t, ...data } = n.data as any; return { id: n.id, type: t, position: { x: Math.round(n.position.x), y: Math.round(n.position.y) }, data } }),
    edges: GE.edges.map((e) => ({ id: e.id, source: e.source, sourceHandle: e.sourceHandle, target: e.target, targetHandle: e.targetHandle })),
    ...(GE.lines ? { view: { lines: GE.lines } } : {}),
  }
}

let openSeq = 0
// false: a later open took the page meanwhile, this answer is not for it
export async function openGraph(id: string): Promise<boolean> {
  const seq = ++openSeq
  forgetSteps()
  GE.id = id
  GE.sel = null
  const [proj, types, doc] = await Promise.all([api(`/api/projects/${id}`), api('/api/graph/types'), api(`/api/projects/${id}/nodes`)])
  if (seq !== openSeq) return false
  GE.proj = proj
  GE.types = types.types
  GE.drawers = types.drawers || {}
  toFlow(doc)
  await loadState()
  return true
}
export async function loadState() {
  const gid = GE.id
  try { const st = await api(`/api/projects/${gid}/nodes/state`); if (GE.id === gid) GE.state = st } catch (e) { banner(tr('graph.stateFailed', { e: (e as Error).message })) }
}
export async function reloadDoc() {
  const gid = GE.id
  const doc = await api(`/api/projects/${gid}/nodes`)
  if (GE.id !== gid) return   // the page moved to another graph meanwhile
  toFlow(doc)
  await loadState()
}

let timer: ReturnType<typeof setTimeout> | undefined
let pending = false
// undo / redo: every save is a step - the graph as it was saved before it (a pause in typing makes a step too)
let saved = ''
const undoSteps: string[] = [], redoSteps: string[] = []
const STEPS = 60
export function touch(delay = 500) {
  pending = true
  clearTimeout(timer)
  timer = setTimeout(flush, delay)
}
// saves go one at a time: a PUT started while another is in flight would carry the old rev (a 409 that throws the edit away)
let chain: Promise<unknown> = Promise.resolve()
export function flush(): Promise<void> {
  clearTimeout(timer)
  const r = chain.then(doFlush, doFlush)
  chain = r.catch(() => {})
  return r
}
async function doFlush() {
  if (!pending || !GE.id) return
  const gid = GE.id
  pending = false
  GE.saving = true
  const now = body()
  if (saved && now !== saved) {
    undoSteps.push(saved)
    if (undoSteps.length > STEPS) undoSteps.shift()
    redoSteps.length = 0
  }
  saved = now
  try {
    const r = await api(`/api/projects/${gid}/nodes`, { method: 'PUT', body: toDoc() })
    if (GE.id === gid) { GE.rev = r.rev; await loadState() }   // the answer of another project's save is not this graph's rev
  } catch (e) {
    const err = e as Error & { status?: number; detail?: any }
    if (GE.id !== gid) return
    if (err.status === 409 && err.detail?.graph) {   // a job wrote a result meanwhile: the server's graph wins
      toFlow(err.detail.graph)
      banner(tr('graph.conflict'))
      await loadState()
    } else banner(tr('graph.notSaved', { e: err.message }))
  } finally { GE.saving = false }
}
export const dirty = () => pending

// A server-side change made outside the canvas' own save (the beat / publish panels' PUT, a job pinning a value): the page
// takes the new rev, or its next save is a 409 that throws the user's edit away. Pending local edits are never dropped:
// with some waiting, only a +1 step (our own PUT) moves the rev; a bigger jump is left to the 409 path.
function patchSnap(snap: string, id: string, data: Record<string, any>) {
  try {
    const d = JSON.parse(snap), n = d.nodes?.find((x: any) => x.id === id)
    if (!n) return snap
    for (const [k, v] of Object.entries(data)) { if (v == null) delete n.data[k]; else n.data[k] = v }
    return JSON.stringify(d)
  } catch { return snap }
}
export async function adoptSaved(id: string, rev: number | undefined, data: Record<string, any> | undefined) {
  if (data) {
    const n = nodeOf(id)
    if (n) { const d = n.data as any; for (const [k, v] of Object.entries(data)) { if (v == null) delete d[k]; else d[k] = v } }
    // the undo steps hold the node as it was: carry the new values into them, or Ctrl+Z would wipe the tuning
    saved = patchSnap(saved, id, data)
    for (let i = 0; i < undoSteps.length; i++) undoSteps[i] = patchSnap(undoSteps[i], id, data)
    for (let i = 0; i < redoSteps.length; i++) redoSteps[i] = patchSnap(redoSteps[i], id, data)
  }
  if (typeof rev !== 'number' || rev <= GE.rev) return
  if (rev === GE.rev + 1) GE.rev = rev
  else if (!pending) await reloadDoc()
}
// after a job: the server's graph moved on (a pinned value, a result) and nothing local waits - take it
export async function syncRev() {
  if (GE.state && GE.state.rev > GE.rev && !pending) await reloadDoc()
}
export const canUndo = () => undoSteps.length > 0 || pending
export const canRedo = () => redoSteps.length > 0

// Ctrl+Z / Ctrl+Shift+Z: the graph a save back (or forward); the result is saved as any edit
async function step(from: string[], to: string[]) {
  await flush()   // an edit not saved yet becomes a step first
  const doc = from.pop()
  if (!doc) return false
  to.push(saved)
  toFlow({ ...JSON.parse(doc), rev: GE.rev })
  if (GE.sel && !nodeOf(GE.sel)) GE.sel = null
  pending = true
  await flush()
  return true
}
export const undo = () => step(undoSteps, redoSteps)
export const redo = () => step(redoSteps, undoSteps)
export function forgetSteps() { undoSteps.length = 0; redoSteps.length = 0; saved = '' }

// a group's nodes: those whose corner lies inside its frame; a selected group brings them along (copy, a template)
export function insideGroup(g: Node): Node[] {
  const d = g.data as any, x0 = g.position.x, y0 = g.position.y
  return GE.nodes.filter((n) => n.id !== g.id && n.position.x >= x0 && n.position.y >= y0 && n.position.x <= x0 + (d.w || 720) && n.position.y <= y0 + (d.h || 420))
}
export function withGroups(ids: string[]): string[] {
  const out = new Set(ids)
  for (const id of ids) { const g = nodeOf(id); if (g && tOf(g) === 'group') for (const n of insideGroup(g)) out.add(n.id) }
  return [...out]
}

// Ctrl+C / Ctrl+V / Ctrl+D: the selected nodes with the links between them; a paste lands a little lower right,
// with new ids (scenes keep their seeds - a copy is the same shot until it is changed)
let clip: { nodes: any[]; edges: any[] } | null = null
let pastes = 0
// a copy is not the writer's: the writer's «Развернуть» finds its nodes by `from` + shot, and would delete the original
// (and overwrite the copy). A copy keeps `from` but is `detached`, unless the writer is copied along - then it points at the new one.
function ownerOf(data: any, ids: Record<string, string>) {
  if (typeof data.from === 'string' && ids[data.from]) data.from = ids[data.from]
  else if (data.from) { data.detached = true; delete data.shot; delete data.made }   // keeps `from`: the look logic reads it
}
// a copied «Монтаж»: its clips, overlays and scene colours point at the copied scenes (the clips get ids of their own)
function remapMontage(data: any, ids: Record<string, string>) {
  if (!data.edit) return
  const e = data.edit
  data.edit = { ...e, clips: (e.clips || []).map((c: any) => ({ ...c, scene: ids[c.scene] || c.scene, id: uid() })),
    off: (e.off || []).map((x: string) => ids[x] || x),
    ...(e.overlays ? { overlays: e.overlays.map((o: any) => ({ ...o, scene: ids[o.scene] || o.scene })) } : {}),
    ...(e.scene_colors ? { scene_colors: Object.fromEntries(Object.entries(e.scene_colors).map(([k, v]) => [ids[k] || k, v])) } : {}) }
}
// a first frame / an item kept for a writer (app/graph_io.from_home): it follows the writer when both are copied
function remapFor(data: any, ids: Record<string, string>) {
  for (const k of ['start_for', 'items_for']) if (typeof data[k] === 'string' && ids[data[k]]) data[k] = ids[data[k]]
}
export function copy(ids: string[]) {
  const set = new Set(ids)
  if (!set.size) return 0
  clip = {
    nodes: GE.nodes.filter((n) => set.has(n.id)).map((n) => ({ id: n.id, position: { ...n.position }, data: JSON.parse(JSON.stringify(n.data)) })),
    edges: GE.edges.filter((e) => set.has(e.source) && set.has(e.target)).map((e) => ({ source: e.source, sourceHandle: e.sourceHandle, target: e.target, targetHandle: e.targetHandle })),
  }
  pastes = 0
  return set.size
}
export function paste(): string[] {
  if (!clip?.nodes.length) return []
  pastes += 1
  const ids: Record<string, string> = Object.fromEntries(clip.nodes.map((n) => [n.id, uid()]))
  const nodes: Node[] = clip.nodes.map((n) => {
    const data = JSON.parse(JSON.stringify(n.data))
    if (Array.isArray(data.order)) data.order = data.order.map((x: string) => ids[x] || x)   // a join's, a montage's, a beat montage's
    if (data.t === 'montage') remapMontage(data, ids)
    remapFor(data, ids)
    ownerOf(data, ids)
    return { id: ids[n.id], type: data.t === 'group' ? 'ggroup' : 'gnode', position: { x: n.position.x + 60 * pastes, y: n.position.y + 60 * pastes }, data,
      zIndex: data.t === 'group' ? -1 : undefined }
  })
  GE.nodes = [...GE.nodes, ...nodes]
  GE.edges = [...GE.edges, ...clip.edges.map((e) => edgeFlow({ ...e, id: uid(), source: ids[e.source], target: ids[e.target] }))]
  touch(150)
  return nodes.map((n) => n.id)
}

// a node at a place, with the data a new node of its type starts with
export function addNode(t: string, x: number, y: number, data: Record<string, any> = {}) {
  const base: Record<string, any> = {
    scene: { takes: [rseed()], take: 0 }, output: { output: { size: '1080p', hdr: false, fps48: false } },
    picture: { seed: rseed(), ...(S.cfg?.defaults?.picture_model === 'flux2' ? { model: 'flux2' } : {}) }, writer: { seconds: S.cfg?.defaults?.seconds || 15, mode: 'auto', mood: 'cinematic live-action film', music: '', ref_photo: false },
    lora: { items: [] }, join: { order: [] }, group: { title: tr('nodes.title.group'), w: 720, h: 420 }, note: { text: '' },
    frame: { at: 'last' }, footage: { start: 0, seconds: null }, sound: { voice: true }, song: { length: 'whole' }, v2v: { strength: 1, guide: 1, seed: rseed() }, facefix: { mode: 'far', strength: 1, seed: rseed() }, music: { volume: 0.9, scene_volume: 0.3, offset: 0, fade_in: 0.5, fade_out: 2 },
  }
  // a free spot: down from where it was asked for, past the nodes it would lie on (a group's frame doesn't count)
  if (t !== 'group') {
    const busy = (yy: number) => GE.nodes.some((m) => tOf(m) !== 'group' && Math.abs(m.position.x - x) < 260 && Math.abs(m.position.y - yy) < 200)
    for (let k = 0; k < 40 && busy(y); k++) y += 110
  }
  const n: Node = { id: uid(), type: t === 'group' ? 'ggroup' : 'gnode', position: { x, y }, data: { ...(base[t] || {}), ...data, t }, zIndex: t === 'group' ? -1 : undefined }
  GE.nodes = [...GE.nodes, n]
  GE.sel = n.id
  touch(200)
  return n
}

// a link, if the ports fit: the same type; a single input loses its old link; a join remembers the order
export function canLink(c: { source: string; sourceHandle?: string | null; target: string; targetHandle?: string | null }) {
  const s = nodeOf(c.source), t = nodeOf(c.target)
  if (!s || !t || s === t || !c.sourceHandle || !c.targetHandle) return false
  return portsFit(GE.types, tOf(s), c.sourceHandle, tOf(t), c.targetHandle, t.data as any) && !wouldLoop(c.source, c.target, c.targetHandle)   // Krea 2 reads no pictures
}
// a hero's «фото» fed by a picture made of that same hero would be a loop (picture <- hero <- picture)
export function wouldLoop(source: string, target: string, handle?: string | null): boolean {
  const t = nodeOf(target)
  if (!t || tOf(t) !== 'hero' || handle !== 'photo') return false
  const seen = new Set<string>(), todo = [source]
  while (todo.length) {
    const x = todo.pop()!
    if (seen.has(x)) continue
    seen.add(x)
    for (const e of GE.edges) if (e.target === x) todo.push(e.source)
  }
  return seen.has(target)
}
export function link(c: { source: string; sourceHandle?: string | null; target: string; targetHandle?: string | null }) {
  if (wouldLoop(c.source, c.target, c.targetHandle)) { banner(tr('nodes.loopPhoto')); return }
  if (!canLink(c)) return
  const t = nodeOf(c.target)!, inp = GE.types[tOf(t)].in[c.targetHandle!]
  let edges = GE.edges
  if (!inp.multi) edges = edges.filter((e) => !(e.target === c.target && e.targetHandle === c.targetHandle))
  if (edges.some((e) => e.source === c.source && e.sourceHandle === c.sourceHandle && e.target === c.target && e.targetHandle === c.targetHandle)) return
  GE.edges = [...edges, edgeFlow({ id: uid(), ...c })]
  if (tOf(t) === 'join') { const d = t.data as any; d.order = [...(d.order || []).filter((x: string) => x !== c.source), c.source] }
  touch(150)
}
// «Нарисовать первый кадр»: a «Картинка» in the scene's drawn look to the left of it, fed by the scene's prompt, its image into «старт»
export function drawFirstFrame(sceneId: string, look: string) {
  const s = nodeOf(sceneId)
  if (!s || inputsOf(sceneId, 'start').length) return
  const pic = addNode('picture', s.position.x - 360, s.position.y, { model: 'krea2', look })
  const pr = inputsOf(sceneId, 'prompt')[0]
  if (pr) link({ source: pr.source, sourceHandle: pr.sourceHandle, target: pic.id, targetHandle: 'text' })
  link({ source: pic.id, sourceHandle: 'image', target: sceneId, targetHandle: 'start' })
  GE.sel = sceneId
}
export function removeNodes(ids: string[]) {
  const gone = new Set(ids)
  GE.nodes = GE.nodes.filter((n) => !gone.has(n.id))
  GE.edges = GE.edges.filter((e) => !gone.has(e.source) && !gone.has(e.target))
  for (const n of GE.nodes) if (tOf(n) === 'join') (n.data as any).order = ((n.data as any).order || []).filter((x: string) => !gone.has(x))
  if (GE.sel && gone.has(GE.sel)) GE.sel = null
  touch(150)
}
export const inputsOf = (id: string, port: string) => GE.edges.filter((e) => e.target === id && e.targetHandle === port)
// a scene's LoRA by reference (app/v2v.py profiles: it reads a clip or a photo + a voice) among its «LoRA» nodes' items
export const refLoraOf = (id: string) => {
  for (const e of inputsOf(id, 'lora')) {
    for (const u of ((nodeOf(e.source)?.data as any)?.items || []) as { id: string }[]) {
      const l = S.loras.find((x) => x.id === u.id)
      if (l?.v2v) return l
    }
  }
  return null
}
export const ENGINE_NAME: Record<string, string> = { h3: 'H3 Ref2VA', ltx23: 'LTX 2.3', ltx25: 'LTX 2.5' }

// «Дублировать ветку»: the node and everything after it, with the links into the branch from outside - a second
// ending, a short version; the copies sit under the originals
export function duplicateBranch(id: string) {
  const branch = new Set([id])
  let grew = true
  while (grew) {
    grew = false
    for (const e of GE.edges) if (branch.has(e.source) && !branch.has(e.target)) { branch.add(e.target); grew = true }
  }
  // the prompts of the copied scenes come along, so the copy's text is edited apart from the original's
  for (const e of GE.edges) {
    const src = nodeOf(e.source)
    if (branch.has(e.target) && e.targetHandle === 'prompt' && src && tOf(src) === 'prompt') branch.add(e.source)
  }
  const nodes = GE.nodes.filter((n) => branch.has(n.id))
  const ys = nodes.map((n) => n.position.y), dy = Math.max(...ys) - Math.min(...ys) + 320
  const ids: Record<string, string> = Object.fromEntries(nodes.map((n) => [n.id, uid()]))
  const copies = nodes.map((n) => {
    const data = JSON.parse(JSON.stringify(n.data))
    if (Array.isArray(data.order)) data.order = data.order.map((x: string) => ids[x] || x)   // a join's, a montage's, a beat montage's
    if (data.t === 'montage') remapMontage(data, ids)
    remapFor(data, ids)
    ownerOf(data, ids)
    if (data.title && n.id === id) data.title = `${data.title} · ${tr('nodes.copy')}`
    return { ...n, id: ids[n.id], position: { x: n.position.x, y: n.position.y + dy }, data, selected: false }
  })
  const edges = GE.edges.filter((e) => branch.has(e.target)).map((e) => edgeFlow({ ...e, id: uid(), source: ids[e.source] || e.source, target: ids[e.target] }))
  GE.nodes = [...GE.nodes, ...copies]
  GE.edges = [...GE.edges, ...edges]
  GE.sel = ids[id]
  touch(150)
}

// a template's nodes as canvas nodes, shifted by (dx, dy), under the new ids `ids` (which may also name nodes that
// are already on the canvas: a piece's stand-in is the selected node)
function templateNodes(list: any[], ids: Record<string, string>, dx: number, dy: number): Node[] {
  return list.map((n) => {
    const data = JSON.parse(JSON.stringify(n.data || {}))
    if (Array.isArray(data.order)) data.order = data.order.map((s: string) => ids[s] || s)
    if (n.type === 'montage') remapMontage(data, ids)
    remapFor(data, ids)
    if (typeof data.from === 'string' && ids[data.from]) data.from = ids[data.from]   // a template's montage of its writer («Кино»)
    if (n.type === 'scene') { data.takes = (data.takes?.length ? data.takes : [0]).map(() => rseed()); data.take = 0 }
    return { id: ids[n.id], type: n.type === 'group' ? 'ggroup' : 'gnode', position: { x: n.position.x + dx, y: n.position.y + dy }, data: { ...data, t: n.type },
      zIndex: n.type === 'group' ? -1 : undefined }
  })
}
const newIds = (list: any[]): Record<string, string> => Object.fromEntries(list.map((n) => [n.id, uid()]))
// a template's nodes at a place (new ids)
export function insert(t: { nodes: any[]; edges: any[] }, x: number, y: number) {
  const ids = newIds(t.nodes)
  const minX = Math.min(...t.nodes.map((n) => n.position.x)), minY = Math.min(...t.nodes.map((n) => n.position.y))
  const nodes = templateNodes(t.nodes, ids, x - minX, y - minY)
  GE.nodes = [...GE.nodes, ...nodes]
  GE.edges = [...GE.edges, ...t.edges.filter((e) => ids[e.source] && ids[e.target]).map((e) => edgeFlow({ ...e, id: uid(), source: ids[e.source], target: ids[e.target] }))]
  touch(150)
  return nodes.map((n) => n.id)
}
// a «кусочек» connected to the node `selId` in place of its stand-in (lib/tplAttach.ts); null - it does not fit that
// node, insert it whole. `sizeOf` - a drawn node's size. One change of the document, so one undo step.
export function attachPiece(t: { nodes: any[]; edges: any[]; attach?: Attach | null }, selId: string, sizeOf: (id: string) => { width?: number; height?: number } | undefined) {
  const s = nodeOf(selId)
  if (!s) return null
  const busy = GE.nodes.filter((n) => tOf(n) !== 'group').map((n) => { const d = sizeOf(n.id); return { x: n.position.x, y: n.position.y, w: d?.width || 256, h: d?.height || 260 } })
  const plan = planAttach(t, t.attach, { id: s.id, type: tOf(s), data: s.data as any, position: s.position }, GE.types, GE.edges, busy)
  if (!plan) return null
  const ids = newIds(plan.nodes)
  ids[t.attach!.node] = s.id
  const nodes = templateNodes(plan.nodes, ids, plan.dx, plan.dy)
  GE.nodes = [...GE.nodes, ...nodes]
  const edges = plan.edges.map((e) => ({ ...e, id: uid(), source: ids[e.source] || e.source, target: ids[e.target] || e.target }))
  GE.edges = [...GE.edges, ...edges.map(edgeFlow)]
  if (tOf(s) === 'join') {   // the clips' order, as link() keeps it
    const d = s.data as any, more = edges.filter((e) => e.target === s.id && e.targetHandle === 'clips').map((e) => e.source)
    if (more.length) d.order = [...(d.order || []).filter((x: string) => !more.includes(x)), ...more]
  }
  touch(150)
  return { ids: nodes.map((n) => n.id), skipped: plan.skipped as AttachPlan['skipped'] }
}

// the server's actions
// one press - one job: until the server has answered, `live()` knows nothing of the job and the buttons are still on
async function sendJob(go: () => Promise<any>, failed?: (e: any) => Promise<boolean>) {
  if (GE.sending) return
  GE.sending = true
  try {
    await flush()
    S.jobs = [...S.jobs, await go()]
  } catch (e) {
    if (!(await failed?.(e))) banner((e as Error).message)
  } finally { GE.sending = false }
}
export const runTo = (targets: string[] = [], quality?: string) => sendJob(() => post(`/api/projects/${GE.id}/nodes/run`, { targets, quality: quality || null }))
// «Сделать ролик» / «Продолжить»; `plan`: the answer about an outdated script (redo - write and lay it out again, keep - shoot as it is)
export const runMake = (quality?: string, plan: 'ask' | 'redo' | 'keep' = 'ask') =>
  sendJob(() => post(`/api/projects/${GE.id}/nodes/make`, { quality: quality || null, model: S.llm || null, plan }), async (e) => {
    if (!e.detail?.ask) return false
    await loadState()   // the idea was changed just now: the bar asks
    return true
  })
export const runLlm = (ids: string[], action = 'write') => sendJob(() => post(`/api/projects/${GE.id}/nodes/llm`, { ids, model: S.llm || null, action }))
export async function expand(id: string) {
  await flush()
  const go = (edited: string) => post(`/api/projects/${GE.id}/nodes/expand`, { node: id, edited })
  try {
    let doc
    try { doc = await go('ask') } catch (e) {
      // «Сценарист клипа» again over nodes the user changed: replace them, or keep them as they are
      const names = (e as any).status === 409 ? (e as any).detail?.edited : null
      if (!names) throw e
      doc = await go(confirm(tr('nodesPanel.clipw.edited', { list: names.join(', ') })) ? 'replace' : 'keep')
    }
    if (doc.job) { S.jobs = [...S.jobs, doc.job]; return }   // a screenplay in Russian: the writer translates it first, then expands (a job)
    toFlow(doc)
    if (doc.untranslated?.length) banner(tr('screenplay.play.untranslated', { list: doc.untranslated.join(', ') }), 'info')
    if (doc.kept?.length) banner(tr('nodesPanel.clipw.kept', { list: doc.kept.join(', ') }), 'info')
    await loadState()
  } catch (e) { banner((e as Error).message) }
}
export async function upload(file: File, kind: 'image' | 'audio' | 'video') {
  const fd = new FormData()
  fd.append('file', file)
  return api<{ file: string; name: string; poster?: string | null }>(`/api/projects/${GE.id}/nodes/upload?kind=${kind}`, { method: 'POST', body: fd })
}
