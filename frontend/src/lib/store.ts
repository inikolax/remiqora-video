// What every screen shares: the server's config, the jobs (polled each second), the system (each 3 s), the
// writer's models and the one picked in the header, the LoRA library, the banners and the open help card.
import { reactive } from 'vue'
import { api } from './api'
import { t } from '../i18n'
import type { Config, Job, LlmList, Lora, OwnDefaults, Sys } from './types'

const KEY = 'h3studio.studio.v1'
interface Form { idea: string; seconds: number; aspect: string; mood: string; mode: string; who: string; music: string; photo: any; photoRole: string; manual: boolean; graph: boolean; video: string
  heroText?: string; heroKind?: string   // «Герой своими словами» (the story's fine settings настройка): cast 1, fixed
  delivery?: string; lookId?: string; lookOwn?: string   // «Подача» and «Вид» (lib/looks.ts), shared by the idea screen and the clip's starts
  clip: boolean; song: string; songFrom: number; songSecs: number; clipVideo: string   // phase 11: a clip from a song
  clipSinger?: boolean; clipFrames?: boolean; clipPlaces?: boolean   // what the clip's job draws after the script: only when ticked
  auto?: boolean; autoPhoto?: any; autoIdea?: string; autoAspect?: string; autoLength?: 'whole' | 'best' | 'own' | 's30'; autoJob?: string; autoQuality?: 'draft' | 'final'; autoScript?: 'writer' | 'own'; autoHero?: boolean; autoFrames?: boolean; autoPlaces?: boolean   // «Сделать ролик» (the home's «Что снимаем?»): the photo, the song's length, the job
  items?: string[]   // the Library items (clothes, props) in the video (ids, at most 4; «Снять ролик с ним» in the library, the home's picker)
  actors?: string[]   // the Library actors cast in the video (ids, at most 3, the pick order = the cast order; the home's «@» and «Актёр»)
  what?: string; ask?: boolean; stops?: string   // «Получится» (lib/home.ts What, '' - as understood); «Останавливаться и спрашивать меня» (lib/flow.ts; ask - the older flag)
  clipLook?: 'writer' | 'own' | 'photo'; clipLookRu?: string; clipGender?: string; clipStory?: 'writer' | 'idea'; clipScenes?: 'all' | 'empty' | 'none'   // «Что пишет сценарист»
  loras?: { id: string; name: string; strength: number }[]; picLoras?: { krea?: { id: string; name: string; strength: number }[]; moss?: { id: string; name: string; strength: number }[]; flux2?: { id: string; name: string; strength: number }[] } }   // the new video's LoRA (LoraSet)
// an error stays until closed (it may be the only word of a lost edit or a failed job); news goes by itself.
// `to`: the page the error is about, a link in the banner
// `act`: one action of the news itself («Вернуть» after a scene was rewritten)
export interface Banner { id: number; text: string; kind: 'error' | 'info'; to?: string; act?: { label: string; run: () => void } }
const saved = (() => { try { return JSON.parse(localStorage.getItem(KEY) || '{}') } catch { return {} } })()

export const S = reactive({
  cfg: null as Config | null,
  jobs: [] as Job[],
  sys: null as Sys | null,
  llms: null as LlmList | null,
  llm: (saved.llm || null) as string | null,
  loras: [] as Lora[],
  kreaLoras: [] as { id: string; name: string; verdict: string; strength?: number }[],   // Krea 2's library (/api/krea/loras)
  projects: [] as Record<string, any>[], moods: [] as string[],
  banners: [] as Banner[],
  help: null as null | { section: string; term: string; x: number; y: number; key: string; text?: string; title?: string },   // text: a field's own words (locales), shown as they are
  guide: null as string | null,   // the help window open: a screen's (lib/guides.ts) or 'app' from the header
  keys: false,                    // the graph's keys sheet
  // the idea screen's form, kept between visits
  form: { idea: '', seconds: 30, aspect: '16:9', mood: 'Кино', mode: 'one', who: 'auto', music: '', photo: null, photoRole: 'start', manual: false, graph: false, video: '',
    clip: false, song: '', songFrom: 0, songSecs: 60, clipVideo: '', ...(saved.form || {}) } as Form,
})

export const keep = () => { try { localStorage.setItem(KEY, JSON.stringify({ form: S.form, llm: S.llm })) } catch { /* private window */ } }

let bannerId = 0
export function banner(text: string, kind: Banner['kind'] = 'error', to?: string, act?: Banner['act']) {
  if (S.banners.some((b) => b.text === text)) return   // the same words again (a retry, a poll): once is enough
  const id = ++bannerId
  S.banners.unshift({ id, text, kind, to, act })
  if (kind === 'info') setTimeout(() => closeBanner(id), 15000)
}
export const closeBanner = (id: number) => { S.banners = S.banners.filter((b) => b.id !== id) }
export const closeBannerText = (text: string) => { S.banners = S.banners.filter((b) => b.text !== text) }

// a job that just ended: the screens that care (a project's writer, the lab's takes) hook in here
type EndHook = (job: Job) => void
const endHooks = new Set<EndHook>()
export const onJobEnd = (fn: EndHook) => { endHooks.add(fn); return () => endHooks.delete(fn) }

// The jobs seen queued or running (the poll's and those a screen put in S.jobs on submitting) and the ends already
// told: a job that ends between two polls, or whose submit a late answer of the poll before it wiped from S.jobs,
// still has its end told - once. One poll at a time: an answer never lands over a newer one.
const seenLive = new Set<string>(), told = new Set<string>()
let polling = false
export async function pollJobs() {
  if (polling) return
  polling = true
  let jobs: Job[]
  try { jobs = await api<Job[]>('/api/jobs') } catch { return } finally { polling = false }
  for (const b of S.jobs) if (live(b)) seenLive.add(b.id)
  S.jobs = jobs
  for (const j of jobs) {
    if (live(j)) { seenLive.add(j.id); continue }
    if (!seenLive.has(j.id) || told.has(j.id) || !['done', 'error', 'cancelled'].includes(j.status)) continue
    told.add(j.id)
    if (j.status === 'error') jobFailed(j)
    endHooks.forEach((fn) => fn(j))
  }
}
// a job seen alive that failed, in a banner wherever the user is: the board only reloads the project, so a frame, a
// take or a portrait that failed simply vanished. The video page and the lab say their own jobs' errors in place.
export const jobKindName = (j: Job) => t(`status.kind.${j.kind === 'autopilot' ? 'autopilot' : ['render', 'take', 'graph', 'scene', 'voice', 'draw', 'frame', 'place', 'lyrics'].includes(stageKind(j)) ? stageKind(j) : stageKind(j) === 'unlike' ? 'frame' : 'writer'}`)
function jobFailed(j: Job) {
  const pid = j.params?.project as string | undefined, here = location.hash.replace(/^#/, '').split('?')[0]
  const to = !pid ? (j.kind === 'scene' ? '/lab' : undefined) : j.kind.startsWith('graph') ? `/g/${pid}` : j.kind === 'release' ? `/${j.params?.canvas ? 'g' : 'p'}/${pid}/release` : `/p/${pid}${j.kind === 'render' ? '/video' : ''}`
  if ((j.kind === 'render' || j.kind === 'scene') && here === to) return
  const what = jobKindName(j), err = j.error || t('misc.jobFailed')
  banner(pid ? t('misc.jobErrorIn', { name: projectName(pid), what, err }) : t('misc.jobError', { what, err }), 'error', here === to ? undefined : to)
}
export async function pollSystem() {
  try { S.sys = await api<Sys>('/api/system') } catch { /* the server is restarting */ }
}
export async function loadLlms() {
  try { S.llms = await api<LlmList>('/api/llm/models') } catch { return }
  const r = S.llms!
  // the writer is chosen on «Настройки» (the server's LLM_MODEL), the same for every browser: a model this browser
  // remembered from before (another device, the old header picker) no longer overrides it - it sent a writer
  // without eyes with a photo while «Настройки» said another (2026-11-04)
  S.llm = r.default || (r.models.some((m) => m.id === S.llm) ? S.llm : r.models[0]?.id || null)
  if (!r.server_ok) banner(t('misc.noLlamaServer'))
}
export async function loadKreaLoras() {
  try { S.kreaLoras = (await api<{ loras: typeof S.kreaLoras }>('/api/krea/loras')).loras } catch { /* no Krea folder: the list stays empty */ }
}
export async function loadLoras() {
  try {
    const list = await api<Lora[]>('/api/loras')
    // the same files: keep the array, so nothing re-renders every 8 s
    if (JSON.stringify(list.map((l) => l.id + l.verdict + l.strength)) !== JSON.stringify(S.loras.map((l) => l.id + l.verdict + l.strength))) S.loras = list
  } catch { /* the lab says it when the folder is empty */ }
}

export async function loadProjects() {
  try { const r = await api('/api/projects'); S.projects = r.projects; S.moods = r.moods } catch (e) { banner((e as Error).message) }
}
export const projectName = (id: string) => S.projects.find((p) => p.id === id)?.name || id
// a video model's card (app/videomodels.py), its short name and colour; a model the server no longer has: its id, grey
export const videoModel = (id: string) => (S.cfg?.video_models || []).find((m) => m.id === id)
// H3 is optional: a NEW choice (idea screen, graph, lab) takes the server's default, the first installed model; a saved
// choice that is not installed (any more) is replaced by it. A STORED project keeps its own (`|| 'h3'` stays there).
export const defaultVideo = () => S.cfg?.default_video_model || 'h3'
export const pickVideo = (id?: string | null) => { const m = id ? videoModel(id) : undefined; return m && !m.imported && !m.missing.length ? m.id : defaultVideo() }
// «Песня → клип»: the model picked while it is installed, else the server's choice for clips (one that shoots to the track first)
export const pickClipVideo = (id?: string | null) => { const m = id ? videoModel(id) : undefined; return m && !m.imported && !m.missing.length ? m.id : S.cfg?.clip_video_model || 'ltx23' }
// the features only MiniMax H3 has (faces from photos - Ref2VA, «H3 · Ref2VA» in «Видео → видео») need its files
export const modelReady = (id: string) => { const m = videoModel(id); return !!m && !m.missing.length }
export const h3Ready = () => modelReady('h3')
export const modelName = (id: string) => videoModel(id)?.short || id
export const modelColor = (id: string) => videoModel(id)?.color || 'var(--rule-3)'
// the LoRA of a video model's own folders (app/loras.py): H3's, LTX 2.3's, LTX 2.5's; an imported model's are its version's
// a scene's LoRA of its model; never one that reads a clip («Видео → видео» picks those: v2vLoras)
export const lorasFor = (model: string) => S.loras.filter((l) => l.model === (model || 'h3').replace(/^rq_/, '').replace(/^wan5b_fast$/, 'wan5b') && !l.v2v)
export const v2vLoras = () => S.loras.filter((l) => l.v2v)
// a «Видео → видео» node's `lora_hint` (a piece of a LoRA's id, set by a template): the LoRA it names when exactly one fits (the server does the same)
export const hintedLora = (hint?: string | null) => {
  const h = (hint || '').trim().toLowerCase()
  const hits = h ? v2vLoras().filter((l) => l.id.toLowerCase().includes(h)) : []
  return hits.length === 1 ? hits[0] : null
}

// «По умолчанию»: the home's form takes the own defaults - all of them when they were just saved (`all`), at the
// start only what this browser never chose (a first visit; a form kept from before keeps its own choices)
export function applyDefaults(d: OwnDefaults | undefined, all = false) {
  if (!d) return
  const mine = saved.form || {}
  const take = (k: string) => all || !(k in mine)
  if (d.video_model && take('video')) S.form.video = d.video_model
  if (d.aspect && take('aspect')) S.form.aspect = d.aspect
  if (d.seconds && take('seconds')) S.form.seconds = d.seconds
  if (d.quality && take('autoQuality')) S.form.autoQuality = d.quality as 'draft' | 'final'
  if (all) keep()
}

let pollsOn = false
export async function start() {
  S.cfg = await api<Config>('/api/config')
  applyDefaults(S.cfg.defaults)
  await Promise.all([loadLlms(), loadLoras(), loadProjects(), pollJobs(), pollSystem()])
  if (pollsOn) return   // a retry after a half-done start must not double the polls
  pollsOn = true
  setInterval(pollJobs, 1000)
  setInterval(pollSystem, 3000)
}

// the interface's language changed: what the server says in words (model cards, problems, LoRA notes) again in it
export async function reloadWords() {
  try { S.cfg = await api<Config>('/api/config') } catch { /* the old words until the next start */ }
  await Promise.all([loadLlms(), loadLoras(), loadProjects()])
}

export const live = (j: Job) => j.status === 'running' || j.status === 'queued'
// a queued job's place in the line (1 = next after the running one): the server's (it follows «В начало очереди»);
// a job just submitted and not yet polled: the queued jobs made before it, plus itself
export const queuePos = (j: Job) => (j.status !== 'queued' ? 0 : j.queue_pos ? j.queue_pos : 1 + S.jobs.filter((x) => x.status === 'queued' && x.id !== j.id && (x.created || 0) < (j.created || 0)).length)
export const queueText = (j: Job) => t('status.queuePos', { n: queuePos(j) })
// a clip's «write» job goes on after the writer (app/clip_api.py): the song's words, the places, the singer, the
// frames - the stage it is at, as the kind of the job that does that alone (the header and the board name it so)
const WRITE_STAGES: Record<string, string> = { lyrics: 'lyrics', grouping: 'places', drawing: 'draw', frames: 'frame', unlike: 'unlike' }
// «Песня → клип» (app/autopilot.py) runs those stages and the render in one job: the stage it is at, likewise
const AUTO_STAGES: Record<string, string> = { words: 'lyrics', write: 'write', hero: 'cast_tries', render: 'render' }
export const stageKind = (j: Job): string => (j.kind === 'autopilot' ? (['places', 'frames'].includes(j.progress?.auto?.stage)
  ? stageKind({ ...j, kind: 'write' }) : AUTO_STAGES[j.progress?.auto?.stage] || 'write')
  : j.kind !== 'write' ? j.kind
  : j.progress?.stage === 'places' ? (j.progress.total ? 'place' : 'places') : WRITE_STAGES[j.progress?.stage] || 'write')
