// Pure rules about templates on the canvas, no Vue and no imports (tools/test_tpl_attach.mjs runs it in node):
// whether two ports fit, which input nodes still have to be filled, and how a «кусочек» (a template with
// `attach: {node, type}`) connects itself to the selected node in place of its stand-in.

export interface PortTypes { [type: string]: { in: Record<string, { type: string; multi: boolean }>; out: Record<string, string> } }

// a «Картинка»'s kind, one rule everywhere (the server: graph.pic_kind): 'flux2' - by reference, it has the «образцы» port;
// 'krea2' - from the text alone. `drawer` only names the model within the kind, the server keeps them together
export const picKind = (data: Record<string, any> | undefined): 'krea2' | 'flux2' => (data?.model === 'flux2' ? 'flux2' : 'krea2')

// an output fits an input of the same data type; a «Картинка» reads pictures («образцы») only with FLUX.2 Klein
export function portsFit(types: PortTypes, sType: string, sHandle: string, tType: string, tHandle: string, tData: Record<string, any>): boolean {
  if (tType === 'picture' && tHandle === 'ref' && picKind(tData) !== 'flux2') return false
  const out = types[sType]?.out[sHandle], inp = types[tType]?.in[tHandle]
  return !!out && !!inp && out === inp.type
}

// what a template asks the user to bring, the same table as app/graph_io.py _NEEDS: the input types and the fields
// that make them «filled»
export const NEEDS: Record<string, string[]> = {
  idea: ['text'], song: ['song', 'file'], photo: ['file', 'photo'], track: ['file'], hero: ['en', 'ru', 'actor', 'file', 'photo'],
  prompt: ['text', 'en', 'ru'], footage: ['file'], item: ['item'],
}
// «Заполните это»: an input node with nothing linked into it and nothing in it (graph_io.digest's `needs`)
export function emptyInput(type: string, data: Record<string, any>, linked: boolean): boolean {
  const need = NEEDS[type]
  return !!need && !linked && !need.some((f) => (typeof data[f] === 'string' ? data[f].trim() : data[f]))
}

// `with` - nodes that only feed the stand-in (its sample prompt): they come along only when the target's input is free
export interface Attach { node: string; type: string; with?: string[] }
export interface Box { x: number; y: number; w: number; h: number }
export interface AttachTarget { id: string; type: string; data: Record<string, any>; position: { x: number; y: number } }
export interface AttachLink { source: string; sourceHandle: string; target: string; targetHandle: string }
export interface AttachPlan {
  nodes: any[]                                             // the template's nodes to add (all but the stand-in)
  dx: number; dy: number                                   // added to their template positions
  edges: AttachLink[]                                      // ids: the template's, except the target's own for the stand-in
  skipped: { port: string; why: 'taken' | 'unfit' }[]      // the target's inputs a link was left out of
}

// the size a node is drawn about as big as, before it is drawn
const sizeOf = (type: string) => ({ w: 256, h: ['scene', 'v2v', 'facefix', 'picture', 'frame'].includes(type) ? 300 : 220 })
const GAP = 24, STEP = 60
const hit = (a: Box, b: Box) => a.x < b.x + b.w + GAP && b.x < a.x + a.w + GAP && a.y < b.y + b.h + GAP && b.y < a.y + a.h + GAP

// the nearest shift up or down that keeps every new box off every existing one (the piece keeps its own layout)
export function freeShift(added: Box[], busy: Box[]): number {
  const free = (dy: number) => added.every((a) => !busy.some((b) => hit({ ...a, y: a.y + dy }, b)))
  if (free(0)) return 0
  for (let k = 1; k <= 400; k++) {
    if (free(k * STEP)) return k * STEP
    if (free(-k * STEP)) return -k * STEP
  }
  return 401 * STEP
}

/** How a piece connects to the selected node, or null when it does not fit it (then it is inserted whole).
 *  `linked` - the graph's existing links (which single inputs of the target are taken); `busy` - the boxes of the
 *  existing nodes, groups' frames left out. */
export function planAttach(tpl: { nodes: any[]; edges: any[] }, attach: Attach | null | undefined, target: AttachTarget | null,
  types: PortTypes, linked: { target: string; targetHandle?: string | null }[], busy: Box[]): AttachPlan | null {
  if (!attach || !target || target.type !== attach.type) return null
  const stand = tpl.nodes.find((n) => n.id === attach.node && n.type === attach.type)
  if (!stand) return null
  const own = new Set(attach.with || []), dropped = new Set<string>()
  const byId = new Map(tpl.nodes.map((n) => [n.id, n]))
  const taken = new Set(linked.filter((e) => e.target === target.id).map((e) => e.targetHandle || ''))
  const edges: AttachLink[] = [], skipped: AttachPlan['skipped'] = []
  for (const e of tpl.edges) {
    const s = byId.get(e.source), t = byId.get(e.target)
    if (!s || !t || (s === stand && t === stand)) continue
    const link = { source: s === stand ? target.id : s.id, sourceHandle: e.sourceHandle, target: t === stand ? target.id : t.id, targetHandle: e.targetHandle }
    if (s === stand && !portsFit(types, target.type, e.sourceHandle, t.type, e.targetHandle, t.data || {})) {
      skipped.push({ port: e.targetHandle, why: 'unfit' })
      continue
    }
    if (t === stand) {
      if (!portsFit(types, s.type, e.sourceHandle, target.type, e.targetHandle, target.data)) { skipped.push({ port: e.targetHandle, why: 'unfit' }); continue }
      if (!types[target.type].in[e.targetHandle].multi) {
        if (taken.has(e.targetHandle) && own.has(s.id)) { dropped.add(s.id); continue }   // the user's own prompt stays, the sample is not needed
        if (taken.has(e.targetHandle)) { skipped.push({ port: e.targetHandle, why: 'taken' }); continue }
        taken.add(e.targetHandle)
      }
    }
    edges.push(link)
  }
  const nodes = tpl.nodes.filter((n) => n !== stand && !dropped.has(n.id))
  const dx = target.position.x - stand.position.x, dy = target.position.y - stand.position.y
  // a group's frame is not an obstacle: it is meant to hold nodes
  const added = nodes.filter((n) => n.type !== 'group').map((n) => ({ x: n.position.x + dx, y: n.position.y + dy, ...sizeOf(n.type) }))
  return { nodes, dx, dy: dy + freeShift(added, busy), edges: edges.filter((e) => !dropped.has(e.source) && !dropped.has(e.target)), skipped }
}
