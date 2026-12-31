// The canvas's pure template rules (frontend/src/lib/tplAttach.ts): a «кусочек» connecting itself to the selected node
// in place of its stand-in, the port rules and «Заполните это». Node 22.18+ (it reads TypeScript by itself); no browser.
//
//     node tools/test_tpl_attach.mjs
import { NEEDS, emptyInput, freeShift, picKind, planAttach, portsFit } from '../frontend/src/lib/tplAttach.ts'

let failed = 0
function ok(cond, what) {
  if (cond) console.log(`  ok  ${what}`)
  else { failed += 1; console.log(`FAIL  ${what}`) }
}
const inp = (type, multi = false) => ({ type, multi })
const types = {
  prompt: { in: {}, out: { text: 'text' } },
  photo: { in: {}, out: { image: 'image' } },
  frame: { in: { clip: inp('clip') }, out: { image: 'image' } },
  picture: { in: { text: inp('text'), ref: inp('image', true) }, out: { image: 'image' } },
  scene: { in: { prompt: inp('text'), start: inp('image'), end: inp('image') }, out: { clip: 'clip' } },
  join: { in: { clips: inp('clip', true) }, out: { video: 'video' } },
}
const node = (id, type, x, y, data = {}) => ({ id, type, position: { x, y }, data })
const edge = (source, sourceHandle, target, targetHandle) => ({ source, sourceHandle, target, targetHandle })

console.log('ports and empty inputs')
ok(portsFit(types, 'prompt', 'text', 'scene', 'prompt', {}), 'text into a prompt')
for (const [data, kind] of [[{}, 'krea2'], [{ model: 'krea2', drawer: 'moss' }, 'krea2'], [{ model: 'flux2' }, 'flux2'], [{ model: 'flux2', drawer: 'flux3' }, 'flux2']])
  ok(picKind(data) === kind && portsFit(types, 'photo', 'image', 'picture', 'ref', data) === (kind === 'flux2'), `a picture ${JSON.stringify(data)}: ${kind}, «образцы» go with it`)
ok(!portsFit(types, 'prompt', 'text', 'scene', 'start', {}), 'text is not a picture')
ok(!portsFit(types, 'photo', 'image', 'picture', 'ref', {}), 'Krea 2 reads no pictures')
ok(portsFit(types, 'photo', 'image', 'picture', 'ref', { model: 'flux2' }), 'FLUX.2 Klein does')
ok(emptyInput('photo', {}, false) && !emptyInput('photo', { file: 'a.png' }, false) && !emptyInput('photo', {}, true), 'a photo: empty until filled or wired')
ok(emptyInput('prompt', { text: '  ' }, false) && !emptyInput('hero', { actor: 'x' }, false), 'blanks are empty, an actor fills a hero')
ok(emptyInput('footage', {}, false) && !emptyInput('footage', { file: 'a.mp4' }, false), 'an own video')
ok(emptyInput('item', {}, false) && !emptyInput('item', { item: 'x' }, false), 'an item from the Library')
ok(!emptyInput('scene', {}, false) && Object.keys(NEEDS).length === 8, 'other nodes are not inputs')

console.log('a piece after a scene: the next scene from its last frame')
const piece = {
  nodes: [node('s', 'scene', 0, 0), node('f', 'frame', 300, 0), node('p', 'prompt', 300, 200, { text: 'x' }), node('n', 'scene', 600, 0), node('j', 'join', 900, 0, { order: ['s', 'n'] })],
  edges: [edge('s', 'clip', 'f', 'clip'), edge('f', 'image', 'n', 'start'), edge('p', 'text', 'n', 'prompt'), edge('s', 'clip', 'j', 'clips'), edge('n', 'clip', 'j', 'clips')],
}
const sel = { id: 'T', type: 'scene', data: {}, position: { x: 1000, y: 500 } }
const at = { node: 's', type: 'scene' }
const self = { x: 1000, y: 500, w: 256, h: 300 }
let r = planAttach(piece, at, sel, types, [], [self])
ok(r && r.nodes.map((n) => n.id).join() === 'f,p,n,j', 'the stand-in is not added')
ok(r.edges.length === 5 && r.edges[0].source === 'T' && r.edges[3].source === 'T' && !r.edges.some((e) => e.source === 's'), "the stand-in's links go from the selected node")
ok(r.dx === 1000 && r.dy === 500 && !r.skipped.length, 'placed around the selected node as around the stand-in')
r = planAttach(piece, at, sel, types, [], [self, { x: 1300, y: 500, w: 256, h: 300 }])
ok(r.dy !== 500, 'moved off an existing node')
const added = r.nodes.map((n) => ({ x: n.position.x + r.dx, y: n.position.y + r.dy }))
ok(added.every((a) => Math.abs(a.x - 1300) >= 256 || Math.abs(a.y - 500) >= 220), 'and on top of none')
ok(freeShift([{ x: 0, y: 0, w: 10, h: 10 }], []) === 0, 'nothing around: no shift')

console.log('a piece before a scene: its first frame')
const before = {
  nodes: [node('pr', 'prompt', 0, 0), node('pic', 'picture', 0, 200), node('s', 'scene', 400, 0)],
  edges: [edge('pic', 'image', 's', 'start'), edge('pr', 'text', 's', 'prompt'), edge('pr', 'text', 'pic', 'text')],
}
r = planAttach(before, at, sel, types, [], [self])
ok(r.edges.filter((e) => e.target === 'T').length === 2 && !r.skipped.length, 'both go into the selected scene')
r = planAttach(before, at, sel, types, [{ target: 'T', targetHandle: 'prompt' }], [self])
ok(r.skipped.length === 1 && r.skipped[0].port === 'prompt' && r.skipped[0].why === 'taken', 'a taken single input is left as it is, and said')
ok(r.edges.length === 2 && r.edges.some((e) => e.target === 'T' && e.targetHandle === 'start') && r.nodes.length === 2, 'the rest is connected')
r = planAttach(piece, at, sel, types, [{ target: 'T', targetHandle: 'prompt' }], [self])
ok(!r.skipped.length, 'links from the selected node take no input of it')

console.log("the stand-in's own sample prompt")
const w = { nodes: [node('pr', 'prompt', 0, 0), node('ph', 'photo', 0, 200), node('s', 'scene', 400, 0)],
  edges: [edge('ph', 'image', 's', 'end'), edge('pr', 'text', 's', 'prompt')] }
const atw = { ...at, with: ['pr'] }
r = planAttach(w, atw, sel, types, [{ target: 'T', targetHandle: 'prompt' }], [self])
ok(r.nodes.length === 1 && r.nodes[0].id === 'ph' && r.edges.length === 1 && !r.skipped.length, "the user's prompt stays, the sample is left out, nothing to say")
r = planAttach(w, atw, sel, types, [], [self])
ok(r.nodes.length === 2 && r.edges.length === 2, 'a scene without a prompt gets the sample')

console.log('a join takes many; Krea 2 takes no sample')
const joined = { nodes: [node('a', 'scene', 0, 0), node('j', 'join', 300, 0)], edges: [edge('a', 'clip', 'j', 'clips')] }
r = planAttach(joined, { node: 'j', type: 'join' }, { ...sel, type: 'join' }, types, [{ target: 'T', targetHandle: 'clips' }], [])
ok(r.edges.length === 1 && r.edges[0].target === 'T', 'a multi input gets one more')
const sample = { nodes: [node('ph', 'photo', 0, 0), node('pic', 'picture', 300, 0, { model: 'flux2' })], edges: [edge('ph', 'image', 'pic', 'ref')] }
r = planAttach(sample, { node: 'pic', type: 'picture' }, { ...sel, type: 'picture' }, types, [], [])
ok(!r.edges.length && r.skipped[0].why === 'unfit', "the selected node's own rules count")

console.log('nothing fits: null')
ok(planAttach(piece, at, { ...sel, type: 'photo' }, types, [], []) === null, 'another type')
ok(planAttach(piece, at, null, types, [], []) === null, 'nothing selected')
ok(planAttach(piece, null, sel, types, [], []) === null, 'not a piece')
ok(planAttach(piece, { node: 'x', type: 'scene' }, sel, types, [], []) === null, 'no such stand-in')

console.log(failed ? `FAILED ${failed}` : 'all ok')
process.exit(failed ? 1 : 0)
