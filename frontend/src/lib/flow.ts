// The six steps of a video - Сценарий → Состав → Места → Кадры → Съёмка → Монтаж - as the home's ribbon shows them
// before the start and the video's own screen will show them after it, and «Останавливаться и спрашивать меня»
// (`stops`). One table for every screen: the server's stages under each step (app/autopilot.py FLOW is its twin,
// tools/test_flow.py holds them equal) and the home's older seven steps (lib/home.ts STEPS, the stage bar's) under each.
import type { RouteEstimate, Step } from './home'

export type FlowStep = 'script' | 'cast' | 'places' | 'frames' | 'shoot' | 'edit'
// never - the whole video by itself; key - the hero's pick and the storyboard before the shooting; every - a pause after every step
// (what «Пошагово» did). The server's default is key too.
export type Stops = 'never' | 'key' | 'every'
export const STOPS: Stops[] = ['never', 'key', 'every']
export const STOPS_DEFAULT: Stops = 'key'

// the server's stages under each step: «Съёмка» holds the storyboard's stop, the trial scene of older projects and the shooting, «Монтаж» the render's assembly
export const FLOW: readonly (readonly [FlowStep, readonly string[]])[] = [
  ['script', ['words', 'write']], ['cast', ['hero']], ['places', ['places']], ['frames', ['frames']], ['shoot', ['storyboard', 'trial', 'render']], ['edit', []],
]
export const FLOW_IDS: FlowStep[] = FLOW.map(([s]) => s)
// the stage bar's seven steps under each of the six
export const FLOW_STEPS: Record<FlowStep, Step[]> = { script: ['words', 'write'], cast: ['hero'], places: ['places'], frames: ['frames'], shoot: ['shoot'], edit: ['montage'] }
// a step named in text or on the canvas: its frame with what it makes inside (lib/icons.ts step-*); in the ribbon the
// tile is the frame and carries the mark alone (mark-*, StepMark.vue)
export const FLOW_ICON: Record<FlowStep, string> = { script: 'step-script', cast: 'step-cast', places: 'step-places', frames: 'step-frames', shoot: 'step-shoot', edit: 'step-edit' }
export const FLOW_MARK: Record<FlowStep, string> = { script: 'mark-script', cast: 'mark-cast', places: 'mark-places', frames: 'mark-frames', shoot: 'mark-shoot', edit: 'mark-edit' }

// a step's tile (StepMark.vue): wait - not yet (grey); next - the first one to come (its colour on the border); run -
// going on (a ring around the tile); ask - the autopilot waits for you here (the border pulses); done - made (a tinted
// fill and a check); stale - made from something changed since (a tinted fill and «!»); off - nothing to do here
// (struck through). `stop` - the studio will stop here and ask (a small pause badge).
export type MarkState = 'wait' | 'next' | 'run' | 'ask' | 'done' | 'stale' | 'off'
// the ribbon's words (FlowRibbon items' `st`: the home's ready / off / stop / '' and the video's done / todo / stale /
// wait / off / run) as the tiles' states: «готово» is done, the first step still to do is «next» - unless a step is going
// on or waiting for you, which is the one to look at then
export function markStates(sts: string[]): { state: MarkState; stop: boolean }[] {
  const busy = sts.some((s) => s === 'run' || s === 'wait')
  const first = busy ? -1 : sts.findIndex((s) => !['done', 'ready', 'off', 'stale'].includes(s))
  return sts.map((s, i) => ({
    state: s === 'done' || s === 'ready' ? 'done' : s === 'run' ? 'run' : s === 'wait' ? 'ask' : s === 'stale' ? 'stale' : s === 'off' ? 'off' : i === first ? 'next' : 'wait',
    stop: s === 'stop',
  }))
}

export const flowOfStage = (stage?: string | null): FlowStep | null => (stage ? FLOW.find(([, st]) => st.includes(stage))?.[0] ?? null : null)
export const flowOfStep = (s: Step): FlowStep => FLOW_IDS.find((f) => FLOW_STEPS[f].includes(s)) || 'script'

// seconds by the six steps, from the estimate's seven (POST /api/autopilot/estimate `steps`); a step that does not run
// is absent
export function flowSecs(est: RouteEstimate | null): Partial<Record<FlowStep, number>> {
  const out: Partial<Record<FlowStep, number>> = {}
  if (!est) return out
  for (const f of FLOW_IDS) {
    const xs = FLOW_STEPS[f].map((s) => est.steps?.[s]).filter((v): v is number => v != null)
    if (xs.length) out[f] = xs.reduce((a, b) => a + b, 0)
  }
  return out
}

// which of the six steps run for the home's settings: «я сам» (own) leaves the writer's work out; the hero is drawn
// when asked for or when Library actors come ready; the places and the frames by their switches. The ribbon and the
// canvas scheme of the home both read it. `run`: the server's stages for these settings (the estimate's `run`,
// autopilot.stages_of) - a stage it leaves out does not run either («Оживить фото»: no portrait, and no places or frames
// for a story of one shot - the photo is its first frame).
export function flowRuns(o: { own: boolean; hero: boolean; places: boolean; frames: boolean; actors: boolean; run?: string[] | null }): Record<FlowStep, boolean> {
  const has = (stage: string) => !o.run || o.run.includes(stage)
  return { script: true, cast: !o.own && (o.actors || (o.hero && has('hero'))), places: !o.own && o.places && has('places'),
    frames: !o.own && o.frames && has('frames'), shoot: !o.own, edit: !o.own }
}

// the older request's flag, as the page kept it before `stops` (f.ask): true - key, false - never
export const stopsOf = (stops?: string | null, ask?: boolean | null): Stops => (STOPS.includes(stops as Stops) ? stops as Stops : ask === false ? 'never' : STOPS_DEFAULT)

// ---- the video's own screen (stage 2): the same six steps with their state (GET /api/projects/{pid}/flow, app/flow.py)
// done - made and as the storyboard is now; todo - not yet; stale - made from something changed since («устарело»);
// wait - the autopilot waits for you here; off - nothing to do in this video; run - a job of this step is going on
// (the page's own: it sees the live jobs)
export type StepState = 'done' | 'todo' | 'stale' | 'wait' | 'off' | 'run'
export type FlowFacts = { id: FlowStep; state: Exclude<StepState, 'run'>; [k: string]: any }
export type ProjectFlow = {
  steps: FlowFacts[]; wait: FlowStep | null; stops: Stops | null; stage: string | null
  paused: boolean; stopped: boolean; error: string | null; finished: boolean; auto: boolean
  // the question of the stop it waits at (the hero's tries), the trial scene shot, what a stage could not do {step: why},
  // what the whole was promised to take and took
  ask?: Record<string, any> | null; trial?: { scene: number | null; file: string | null } | null; notes?: Partial<Record<FlowStep, string>>
  times?: { promised: number; actual: number } | null
}
// what an edit makes old before it is made (POST /api/projects/{pid}/flow/cost): scene numbers shot again, frames
// left old, the video assembled again, the minutes
export type FlowCost = { reshoot: number[]; frames: number[]; montage: boolean; seconds: number; nothing: boolean; quality?: string }

// the step a job of the project works on: the writer - «Сценарий», the hero's tries and portrait - «Состав», the
// places, the frames, the shooting - «Съёмка» (its assembly, music and RTX - «Монтаж»); the autopilot by its stage
const JOB_STEP: Record<string, FlowStep> = { write: 'script', rewrite: 'script', translate: 'script', cast_tries: 'cast', draw: 'cast', describe: 'cast',
  voice: 'cast', place: 'places', places: 'places', frame: 'frames', render: 'shoot', take: 'shoot' }
const ASSEMBLY = ['assembling', 'mixing', 'upscaling', 'interpolating', 'finishing']
export function jobStep(j: { kind: string; progress?: any }): FlowStep | null {
  if (j.kind === 'autopilot') {
    const st = j.progress?.auto?.stage as string | undefined
    if (st === 'render' && ASSEMBLY.includes(j.progress?.stage)) return 'edit'
    return flowOfStage(st)
  }
  if (j.kind === 'render' && ASSEMBLY.includes(j.progress?.stage)) return 'edit'
  return JOB_STEP[j.kind] || null
}

// ---- the canvas (stage 5): which step of the six a graph node belongs to - a small label and
// colour on the node, the same steps the ribbon shows. The graph's own node types (app/graph.py TYPES) and the video's
// graph view's info nodes (lib/graph.ts) both read it; a note or a group belongs to none.
// the colour of a step (the same as styles/graph.css gives a node of it): for the pictures that are not the canvas itself
export const STEP_COLOR: Record<FlowStep, string> = { script: '#c084fc', cast: '#f472b6', places: '#4ade80', frames: '#facc15', shoot: '#38bdf8', edit: '#fb923c' }
export const NODE_STEP: Record<string, FlowStep> = {
  idea: 'script', writer: 'script', clip_writer: 'script', pool_writer: 'script', screenplay: 'script', series: 'script', prompt: 'script', song: 'script',
  hero: 'cast', item: 'cast',
  photo: 'frames', footage: 'frames', picture: 'frames', frame: 'frames',
  scene: 'shoot', v2v: 'shoot', facefix: 'shoot', lora: 'shoot', sound: 'shoot',
  join: 'edit', montage: 'edit', beat_montage: 'edit', track: 'edit', music: 'edit', output: 'edit',
}
// a «Картинка» drawn as a place (a clip writer's «Место: …», data.place) belongs to «Места»
export const nodeStep = (type: string, data?: Record<string, any>): FlowStep | null => (type === 'picture' && data?.place ? 'places' : NODE_STEP[type] || null)
