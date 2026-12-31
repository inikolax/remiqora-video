// The home's one state and its one request, shared by both modes («Просто» and «Профи») and every piece of the home
// (components/home/*): what was given (the words, a song, a photo, the actors), «Получится», the length, the six steps'
// switches, the time's estimate, «Останавливаться и спрашивать меня» (`stops`, lib/flow.ts) and «Сделать ролик» - the
// autopilot, the only start: every setting of the home travels in its request (plan()), on every path (the older
// «Пошагово» is `stops: every`). The two modes are two views of the same fields and the same submit - nothing is
// forked. The page calls useHome() once and provides it; the pieces take it with injectHome().
import { computed, inject, onMounted, onUnmounted, provide, reactive, ref, watch } from 'vue'
import type { InjectionKey, UnwrapNestedRefs } from 'vue'
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { api, post } from './api'
import { type Actor, faceUrl, listActors } from './library'
import { type Item, type ItemKind, MAX_ITEMS, itemPhoto, kindLabel, loadItems } from './items'
import { S, banner, keep, live, loadProjects, onJobEnd, pickClipVideo, pickVideo } from './store'
import { dec } from './format'
import { AUTO, L, type LookChoice, formChoice, lookOf, toForm } from './looks'
import { CLIP_IDEA, type RouteEstimate, type Step, type What, WHATS, dropsGiven, fits, proLeft, storyClash, understand, unused } from './home'
import type { Song } from './types'
import { B, checkBeatJob } from './beat'
import { FLOW_IDS, type FlowStep, type Stops, flowRuns, stopsOf } from './flow'
import { LENGTHS } from './consts'
import { type Idea, ideaText } from './ideas'
import { picFams } from './loraCatalog'
import { takeHandoff } from './sendTo'
const MODE_KEY = 'rv.home.mode.v1'
const VIEW_KEY = 'rv.home.plan.v1'
const OPEN_KEY = 'rv.home.planOpen.v1'   // the plan's detailed view, open or folded, per mode: { easy?: bool, pro?: bool }
function readOpen(): { easy?: boolean; pro?: boolean } {
  try { const v = JSON.parse(localStorage.getItem(OPEN_KEY) || '{}'); return v && typeof v === 'object' ? v : {} } catch { return {} }
}
function readMode(): 'easy' | 'pro' {
  try { return localStorage.getItem(MODE_KEY) === 'pro' ? 'pro' : 'easy' } catch { return 'easy' }   // a first visit: «Просто»
}

function readView(): 'steps' | 'nodes' {
  try { return localStorage.getItem(VIEW_KEY) === 'nodes' ? 'nodes' : 'steps' } catch { return 'steps' }
}

export function useHome() {
  const router = useRouter()
  const { t } = useI18n()
  const f = S.form
  const set = (k: keyof typeof f, v: any) => { (f as any)[k] = v; keep() }
  const choice = computed(() => formChoice(f))
  const setChoice = (v: LookChoice) => { Object.assign(f, toForm(v)); keep() }
  // a frame sent here from another screen («В идею», lib/sendTo.ts) is the photo given
  const sent = takeHandoff('idea')
  if (sent) { set('autoPhoto', sent); banner(t('sendto.gotIdea'), 'info') }

  // ---- what was given: the words, a song, a photo (or a video's frame)
  const song = ref<Song | null>(null)
  const loading = ref(0)
  const over = ref(false)
  let overDepth = 0   // dragenter / dragleave of the children: the hint stays until the file leaves the form itself
  const ideaEl = ref<HTMLTextAreaElement | null>(null)
  const AUDIO = /\.(mp3|wav|m4a|flac|ogg|aac)$/i, IMAGE = /\.(png|jpe?g|webp)$/i, VIDEO = /\.(mp4|mov|webm|mkv|m4v)$/i
  const ACCEPT = { song: 'audio/*,.mp3,.wav,.m4a,.flac,.ogg', photo: 'image/png,image/jpeg,image/webp', video: 'video/*,.mp4,.mov,.webm,.mkv' }
  const SOURCES = ['song', 'photo', 'video'] as const
  const SRC_ICON = { song: 'music', photo: 'image', video: 'camera' }
  async function loadSong(id: string) {
    if (!id) return
    try { song.value = await api<Song>(`/api/songs/${id}`) } catch { song.value = null; set('song', '') }
  }
  // a file that does not fit: said under the box, with what stays
  const err = ref('')
  function badFile(name: string) {
    const k = song.value && photo.value ? 'both' : song.value ? 'song' : photo.value ? 'photo' : 'none'
    err.value = t('home.badFile', { name, kept: t(`home.kept.${k}`) }).trim()
  }
  async function upload(file: File) {
    const fd = new FormData()
    fd.append('file', file)
    const kind = file.type.startsWith('audio/') || AUDIO.test(file.name) ? 'song' : file.type.startsWith('image/') || IMAGE.test(file.name) ? 'photo'
      : file.type.startsWith('video/') || VIDEO.test(file.name) ? 'video' : ''
    if (!kind) { badFile(file.name); return }
    err.value = ''
    loading.value++
    try {
      if (kind === 'song') { song.value = await api<Song>('/api/songs', { method: 'POST', body: fd }); set('song', song.value.id); set('songFrom', 0) }
      else set('autoPhoto', await api(kind === 'photo' ? '/api/frames' : '/api/frames/video', { method: 'POST', body: fd }))
    } catch (e) { err.value = (e as Error).message } finally { loading.value-- }
  }
  const addFiles = (files?: FileList | null) => { for (const x of Array.from(files || [])) upload(x) }
  const fromInput = (e: Event) => { const el = e.target as HTMLInputElement; addFiles(el.files); el.value = '' }
  const dragIn = () => { overDepth++; over.value = true }
  const dragOut = () => { overDepth = Math.max(0, overDepth - 1); if (!overDepth) over.value = false }
  const onDrop = (e: DragEvent) => { overDepth = 0; over.value = false; addFiles(e.dataTransfer?.files) }
  const dropSong = () => { song.value = null; set('song', '') }
  const photo = computed(() => f.autoPhoto as { name: string; url: string; from_video?: string } | null)
  const empty = computed(() => !(f.idea || '').trim() && !song.value && !photo.value && !loading.value)

  // ---- «Поняли так» and «Не так? Изменить»
  const has = computed(() => ({ song: !!song.value, photo: !!photo.value, text: f.idea || '', actors: (f.actors || []).length }))
  const guessed = computed(() => understand(has.value.song, has.value.photo, has.value.text, has.value.actors))
  // a picked actor is a hero: a kind remembered without heroes («История», «Клип») takes its hero kind, else the
  // server drops the actors and draws a hero of its own (2026-12-10, «Танцует лезгинку»)
  const heroed = (w: What): What => (has.value.actors ? (w === 'story' ? 'story_hero' : w === 'clip' ? 'clip_hero' : w) : w)
  const what = computed<What | ''>(() => (f.what && f.what !== 'beat' && fits(heroed(f.what as What), has.value.song, has.value.photo, has.value.text, has.value.actors) ? heroed(f.what as What) : guessed.value))
  const options = computed(() => WHATS.filter((w) => fits(w, has.value.song, has.value.photo, has.value.text, has.value.actors)))
  // «Бит-клип» is not a way of the box's own route: it opens its own form (BeatStart.vue), the song stays
  const force = (w: What) => { if (w === 'beat') { panel.value = 'beat'; return } set('what', w === guessed.value ? '' : w) }
  const isClip = computed(() => what.value.startsWith('clip'))

  // ---- the cast: Library actors who play in the video (f.actors, ids in pick order; the chips are the truth, the «@Имя»
  // in the words is only a mark). They take the hero's place; a clip takes one.
  const MAX_CAST = 3
  const actors = ref<Actor[]>([])
  const actorsState = ref<'' | 'loading' | 'error'>('')
  let actorsLoaded = false
  const castIds = computed(() => f.actors || [])
  const cast = computed(() => castIds.value.map((id) => actors.value.find((a) => a.id === id)).filter((a): a is Actor => !!a))
  // only an actor with a picture can play
  const actorOk = (a: Actor) => !!a.has_photo || ['face', 'ref', 'photo'].some((k) => a.images?.[k] != null)
  const actorFace = (a: Actor) => faceUrl(a) || (a.images?.ref != null ? `/api/actors/${a.id}/image/ref?v=${a.images.ref}` : '')
  async function loadActors(force = false) {
    if (actorsState.value === 'loading' || (actorsLoaded && !force)) return
    actorsState.value = 'loading'
    try {
      actors.value = await listActors()
      actorsLoaded = true
      actorsState.value = ''
      // an id the Library no longer has is dropped silently
      const keep = castIds.value.filter((id) => actors.value.some((a) => a.id === id))
      if (keep.length !== castIds.value.length) set('actors', keep)
    } catch { actorsState.value = 'error' }
  }
  const castNote = ref('')
  let noteTimer = 0
  function say(msg: string) { castNote.value = msg; clearTimeout(noteTimer); if (msg) noteTimer = window.setTimeout(() => { castNote.value = '' }, 6000) }
  // the actors a list shows for a typed fragment: the ones that can play first, the dimmed ones after
  function actorsFor(q: string): Actor[] {
    const w = q.trim().toLowerCase()
    const all = actors.value.filter((a) => !w || (a.name || '').toLowerCase().includes(w))
    return [...all.filter(actorOk), ...all.filter((a) => !actorOk(a))]
  }
  // true: the actor is in the cast now
  function pickActor(a: Actor): boolean {
    say('')
    if (castIds.value.includes(a.id)) return true
    if (!actorOk(a)) { say(t('homemodes.castNoPhoto', { name: a.name })); return false }
    if (castIds.value.length >= MAX_CAST) { say(t('homemodes.castFull')); return false }
    set('actors', [...castIds.value, a.id])
    return true
  }
  const reEsc = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
  function dropActor(id: string) {
    const a = actors.value.find((x) => x.id === id)
    say('')
    set('actors', castIds.value.filter((x) => x !== id))
    // its «@Имя» goes from the words too (the other way round - deleting the mark by hand - leaves the chip)
    if (a?.name && f.idea) set('idea', f.idea.replace(new RegExp(`(^|\\s)@${reEsc(a.name)}(?![\\p{L}\\p{N}_]) ?`, 'giu'), '$1'))
  }
  // ---- the Library's items in the video (f.items, ids in pick order, at most MAX_ITEMS; the chips are the truth, «@Имя»
  // in the words only a mark): the clothes are worn by the main hero, the props are shown where the scenes name them.
  // Alone they make no video: an idea, a song, a photo or a video is still needed («Поняли так» does not count them).
  const itemsAll = ref<Item[]>([])
  const itemKinds = ref<ItemKind[]>([])
  const itemsState = ref<'' | 'loading' | 'error'>('')
  let itemsLoaded = false
  const itemIds = computed(() => f.items || [])
  const chosenItems = computed(() => itemIds.value.map((id) => itemsAll.value.find((a) => a.id === id)).filter((a): a is Item => !!a))
  const itemOk = (a: Item) => a.images?.photo != null   // only an item with a photo goes into the frames
  const itemPic = (a: Item) => itemPhoto(a)
  const itemKind = (k: string) => kindLabel(itemKinds.value, k)
  async function loadItemsList(force = false) {
    if (itemsState.value === 'loading' || (itemsLoaded && !force)) return
    itemsState.value = 'loading'
    try {
      const r = await loadItems()
      itemsAll.value = r.items
      itemKinds.value = r.kinds
      itemsLoaded = true
      itemsState.value = ''
      const keep = itemIds.value.filter((id) => itemsAll.value.some((a) => a.id === id))   // a deleted item is dropped silently
      if (keep.length !== itemIds.value.length) set('items', keep)
    } catch { itemsState.value = 'error' }
  }
  // the items a list shows for a typed fragment (the name or the Russian words): the clothes, then the props; in each
  // the ones with a photo first
  function itemsFor(q: string): Item[] {
    const w = q.trim().toLowerCase()
    const all = itemsAll.value.filter((a) => !w || (a.name || '').toLowerCase().includes(w) || (a.desc_ru || '').toLowerCase().includes(w))
    return (['clothes', 'props'] as const).flatMap((g) => {
      const rows = all.filter((a) => (a.group || 'props') === g)
      return [...rows.filter(itemOk), ...rows.filter((a) => !itemOk(a))]
    })
  }
  // true: the item is in the video now
  function pickItem(a: Item): boolean {
    say('')
    if (itemIds.value.includes(a.id)) return true
    if (!itemOk(a)) { say(t('homemodes.itemNoPhotoNote', { name: a.name })); return false }
    if (itemIds.value.length >= MAX_ITEMS) { say(t('homemodes.itemsFull', { n: MAX_ITEMS })); return false }
    set('items', [...itemIds.value, a.id])
    return true
  }
  function dropItem(id: string) {
    const a = itemsAll.value.find((x) => x.id === id)
    say('')
    set('items', itemIds.value.filter((x) => x !== id))
    if (a?.name && f.idea) set('idea', f.idea.replace(new RegExp(`(^|\\s)@${reEsc(a.name)}(?![\\p{L}\\p{N}_]) ?`, 'giu'), '$1'))
  }
  const itemsReq = () => (itemIds.value.length ? { items: itemIds.value.slice(0, MAX_ITEMS) } : {})
  // a clip is shot with one actor: the first
  const castClipNote = computed(() => isClip.value && castIds.value.length > 1)
  const actorsReq = () => {
    const ids = isClip.value ? castIds.value.slice(0, 1) : castIds.value.slice(0, MAX_CAST)
    return ids.length ? { actors: ids } : {}
  }
  // «Поняли так» with the names: «История с героями: Марина, Макс»
  const castNames = computed(() => cast.value.map((a) => a.name).join(', '))
  function whatName(w: string): string {
    if (castIds.value.length && ['clip_hero', 'story_hero', 'story_start'].includes(w)) {
      const names = castNames.value || t('homemodes.castSome')
      return w === 'clip_hero' ? t('homemodes.castWhat.clip', { names }) : t(`homemodes.castWhat.${w === 'story_start' ? 'start' : 'story'}${castIds.value.length > 1 ? 'N' : '1'}`, { names })
    }
    return t(`home.what.${w}`)
  }
  function whatSub(w: string): string {
    if (castIds.value.length && ['clip_hero', 'story_hero', 'story_start'].includes(w)) return t(`homemodes.castSub.${w === 'clip_hero' ? 'clip' : w === 'story_start' ? 'start' : 'story'}`)
    return t(`home.whatSub.${w}`)
  }

  // ---- the length: a song's piece (whole / the best minute / own piece / 30 s), a story's seconds
  const length = computed(() => f.autoLength || 'whole')
  const ownSecs = computed(() => (song.value ? Math.max(4, Math.min(f.songSecs || 60, song.value.duration)) : 0))
  const ownFrom = computed(() => (song.value ? Math.max(0, Math.min(f.songFrom, song.value.duration - ownSecs.value)) : 0))
  const OWN = computed<[number, string][]>(() => [[30, `30 ${t('common.s')}`], [45, `45 ${t('common.s')}`], [60, `1 ${t('common.min')}`], [90, `${dec(1.5)} ${t('common.min')}`]])
  const songSecs = computed(() => (!song.value ? 0 : length.value === 'own' ? ownSecs.value : length.value === 'best' && song.value.duration > 75 ? 60
    : length.value === 's30' && song.value.duration > 45 ? 30 : song.value.duration))
  const CLIP_LENGTHS = ['whole', 'best', 'own', 's30'] as const
  // «Останавливаться и спрашивать меня»: never | key | every (the older f.ask: true - key, false - never); key by default,
  // as on the server
  const stops = computed<Stops>(() => stopsOf(f.stops, f.ask))
  const setStops = (v: Stops) => { set('stops', v); set('ask', v !== 'never') }
  const ask = computed(() => stops.value !== 'never')
  // ▶ the own piece of the song, as the clip form plays it: while it plays a click inside the piece seeks there, a click
  // outside moves the piece and plays on from its new start; it stops at the piece's end
  const audio = ref<HTMLAudioElement | null>(null)
  const head = ref<number | null>(null)
  function listen() {
    const a = audio.value
    if (!a || !song.value) return
    if (head.value !== null) { a.pause(); head.value = null; return }
    a.currentTime = ownFrom.value
    head.value = ownFrom.value
    a.play().catch(() => { head.value = null })
  }
  function seek(t: number) {
    if (audio.value) { audio.value.currentTime = t; head.value = t }
  }
  function onTime() {
    const a = audio.value
    if (!a || head.value === null) return
    if (a.currentTime >= ownFrom.value + ownSecs.value) { a.pause(); head.value = null } else head.value = a.currentTime
  }
  watch(ownFrom, (v) => { if (head.value !== null && audio.value) { audio.value.currentTime = v; head.value = v } })
  watch(() => [song.value?.id, isClip.value, length.value], () => { audio.value?.pause(); head.value = null })

  // ---- the route «Как снимаем»: what the autopilot runs. Defaults: everything. A look that draws every frame
  // (`needs_frame`) holds the frames on; the places only with the frames.
  const own = computed(() => f.autoScript === 'own')
  const hero = computed(() => f.autoHero !== false)
  const forced = computed(() => !!lookOf(choice.value.look)?.needs_frame)
  const frames = computed(() => f.autoFrames !== false || forced.value)
  const places = computed(() => frames.value && f.autoPlaces !== false)
  const runs = () => ({ script: own.value ? 'own' : 'writer', hero: hero.value, frames: frames.value, places: places.value })
  function toggle(s: Step) {
    if (s === 'write') set('autoScript', own.value ? 'writer' : 'own')
    else if (s === 'hero') set('autoHero', !hero.value)
    else if (s === 'frames' && !forced.value) set('autoFrames', !frames.value)
    else if (s === 'places') {   // places need the frames: turning them on turns those on too
      if (!frames.value) { set('autoFrames', true); set('autoPlaces', true) } else set('autoPlaces', !places.value)
    }
  }
  const videoId = computed(() => (isClip.value ? pickClipVideo(f.clipVideo) : pickVideo(f.video)))
  const setModel = (id: string) => set(isClip.value ? 'clipVideo' : 'video', id)
  const aspect = computed(() => (f.aspect === '9:16' || f.aspect === '1:1' ? f.aspect : '16:9'))
  // «Качество» (Профи): the autopilot's own field; the final unless the user picked a draft, as before there was a choice
  const quality = computed<'draft' | 'final'>(() => (f.autoQuality === 'draft' ? 'draft' : 'final'))

  // ---- the request of either button
  const runErr = ref('')
  const busy = ref(false)
  const songLength = () => (length.value === 'own' ? { length: 'own', start: ownFrom.value, seconds: ownSecs.value }
    : length.value === 's30' ? { length: 'best', seconds: 30 } : { length: length.value })
  // with actors the photo is never a hero's face (the server says 400 to that pair, autopilot.misfit): a clip leaves
  // it out (the actor is its hero), a story uses it only as the first frame («story_start»)
  const usesPhoto = () => ['clip_hero', 'story_hero', 'story_start'].includes(what.value) && photo.value
    && !(castIds.value.length && what.value !== 'story_start') ? photo.value.name : null
  // what the photo chip says when actors are cast, or when the kind picked leaves it out ('' - nothing to add); the
  // song chip likewise (a story takes no song): a thing given is never left out without a word (2026-12-10 audit)
  const left = computed(() => unused(what.value, has.value.song, has.value.photo, has.value.actors))
  const photoNote = computed(() => (!photo.value ? '' : left.value.photo ? t('homemodes.photoUnused', { what: whatName(what.value) })
    : !castIds.value.length ? '' : isClip.value ? t('homemodes.photoNoClip')
    : what.value === 'story_start' ? t('homemodes.photoStart') : t('homemodes.photoNoHero')))
  const songNote = computed(() => (left.value.song ? t('homemodes.songUnused', { what: whatName(what.value) }) : ''))
  const heroReq = () => (castIds.value.length ? {} : (f.heroText || '').trim() ? { hero_text: (f.heroText || '').trim(), hero_kind: f.heroKind || 'person' } : {})
  const looksReq = () => ({ delivery: choice.value.delivery, look: choice.value.look, look_own: choice.value.look_own })
  // the LoRA of the steps: the video's («Съёмка»), Krea 2's and FLUX.2 Klein's («Состав» / «Места», «Кадры»)
  const lorasReq = () => ({ loras: f.loras || [], pic_loras: f.picLoras || {} })
  // the autopilot's request without the words and the writer (the estimate's too): every setting of the home
  const plan = () => (isClip.value
    ? { what: what.value, song: f.song, photo: usesPhoto(), aspect: aspect.value, ...songLength(), video_model: videoId.value, quality: quality.value, stops: stops.value, ...runs(), ...looksReq(), ...lorasReq(), ...actorsReq(), ...itemsReq() }
    : { what: what.value, photo: usesPhoto(), seconds: f.seconds, mode: f.who || 'auto', aspect: aspect.value, video_model: videoId.value, quality: quality.value, stops: stops.value,
        music: (f.music || '').trim(), ...runs(), ...looksReq(), ...lorasReq(), ...heroReq(), ...actorsReq(), ...itemsReq() })
  // a story's pair that cannot work (the server's story_misfit says the same with a 400): said before the start
  const clash = computed(() => storyClash(what.value, f.who || 'auto', own.value, !!photo.value, castIds.value.length ? '' : f.heroText || '', castIds.value.length))
  function ready() {
    err.value = ''
    runErr.value = ''
    if (!what.value) { err.value = t('home.nothing'); ideaEl.value?.focus(); return false }
    if (loading.value) return false
    // a clip's idea is one line: said, never cut (it was cut to 600 characters without a word)
    if (isClip.value && (f.idea || '').trim().length > CLIP_IDEA) { err.value = t('homemodes.clipIdeaLong', { n: CLIP_IDEA, have: (f.idea || '').trim().length }); ideaEl.value?.focus(); return false }
    if (clash.value) { err.value = t(`homemodes.clash.${clash.value}`); return false }
    return true
  }

  // the route's time: the server's own estimate, asked again a moment after the form settles (the idea's words don't
  // change it - only that there is one)
  const est = ref<RouteEstimate | null>(null)
  let estTimer = 0, estSeq = 0
  const estBody = computed(() => (what.value ? JSON.stringify({ ...plan(), idea: (f.idea || '').trim().length >= 3 ? 'idea' : '' }) : ''))
  watch(estBody, (b) => {
    clearTimeout(estTimer)
    if (!b) { est.value = null; return }
    const seq = ++estSeq
    estTimer = window.setTimeout(async () => {
      try { const r = await post('/api/autopilot/estimate', JSON.parse(b)); if (seq === estSeq) est.value = r } catch { if (seq === estSeq) est.value = null }
    }, 350)
  }, { immediate: true })

  // «Сделать ролик»: the autopilot, the only start; its project opens as soon as there is one (with «на каждом шаге»
  // the job pauses after the script there, and the project's bar says «Дальше»)
  const job = computed(() => (f.autoJob ? S.jobs.find((j) => j.id === f.autoJob) : undefined))
  const showBar = computed(() => !!job.value && (live(job.value) || job.value.status === 'error'))
  watch(() => job.value?.params?.project, (pid) => { if (pid && job.value && (live(job.value) || job.value.status === 'done')) { set('autoJob', ''); router.push(`/p/${pid}`) } })
  async function make() {
    if (!ready()) return
    busy.value = true
    try {
      const r = await post('/api/autopilot', { ...plan(), idea: (f.idea || '').trim(), model: S.llm || null })
      S.jobs = [...S.jobs, r]
      set('autoJob', r.id)
    } catch (e) { runErr.value = (e as Error).message } finally { busy.value = false }
  }

  // «Открыть на холсте» (stage 5): the very request «Сделать ролик» sends - the server lays it out as the graph's nodes
  // (POST /api/graphs/from-home): the idea, the actors and the photo as heroes, the song and its piece, the look, the
  // frame, the length, the model, the quality, the LoRA; nothing typed here is asked again on the canvas
  const canvasBusy = ref(false)
  async function openCanvas() {
    if (canvasBusy.value) return
    err.value = ''
    runErr.value = ''
    canvasBusy.value = true
    try {
      const idea = (f.idea || '').trim()   // whole: the canvas keeps the words as typed (they were cut to 600 for a clip)
      // nothing given yet: an empty canvas with the frame and the model, as before
      const r = what.value ? await post('/api/graphs/from-home', { ...plan(), idea })
        : await post('/api/graphs', { name: t('idea.graph'), aspect: aspect.value, template: null, video_model: videoId.value })
      router.push(`/g/${r.project}`)
    } catch (e) { runErr.value = (e as Error).message; canvasBusy.value = false }
  }

  // ---- «Профи»: the step whose own settings are open under the ribbon ('' - none; «Просто» closes it)
  const openStep = ref<FlowStep | ''>('')
  const toggleStep = (s: FlowStep) => { openStep.value = openStep.value === s ? '' : s }
  // the photo's role in a story without actors: the hero's face (story_hero) or the first frame (story_start) - the
  // same choice «Получится» makes, said on the photo's chip
  const photoRole = computed<'hero' | 'start' | ''>(() => (what.value === 'story_start' ? 'start' : what.value === 'story_hero' ? 'hero' : ''))
  const setPhotoRole = (r: 'hero' | 'start') => force(r === 'start' ? 'story_start' : 'story_hero')
  // ---- the forms the other ways in open: own prompts (an empty storyboard), the clip's whole form, the beat clip
  const panel = ref<'' | 'manual' | 'clip' | 'beat'>(B.job ? 'beat' : '')   // a beat clip going on shows its bar
  const openPanel = (p: typeof panel.value) => { panel.value = panel.value === p ? '' : p }
  const manualName = ref('')
  const manualSecs = ref(30)
  async function openManual() {
    busy.value = true
    try {
      const r = await post('/api/projects', { idea: manualName.value, seconds: manualSecs.value, mode: 'one', aspect: aspect.value, manual: true,
        video_model: pickVideo(f.video), loras: f.loras || [], pic_loras: f.picLoras || {} })
      router.push(`/p/${r.project}`)
    } catch (e) { banner((e as Error).message); busy.value = false }
  }

  // a writer's job just ended: the videos' badges and names change
  let off: () => void
  onMounted(() => {
    loadProjects(); loadSong(f.song); if (castIds.value.length) loadActors(); if (itemIds.value.length) loadItemsList(); off = onJobEnd(() => loadProjects())
    if (B.job) checkBeatJob().then(() => { if (!B.job && panel.value === 'beat') panel.value = '' })   // the job is over or unknown: the form is not "going on"
  })
  onUnmounted(() => {
    off?.(); audio.value?.pause(); clearTimeout(estTimer); clearTimeout(noteTimer)
  })
  watch(() => f.song, (id) => { if (id && id !== song.value?.id) loadSong(id) })

  // ---- «Профи»'s choices «Просто» does not show but the video takes: said under the plan's line in «Просто»
  const proHidden = computed(() => proLeft({ quality: quality.value, model: videoId.value,
    defModel: (isClip.value ? S.cfg?.clip_video_model : S.cfg?.default_video_model) || videoId.value, who: f.who || 'auto', music: f.music || '',
    loras: (f.loras || []).length, picLoras: picFams().reduce((s, m) => s + (f.picLoras?.[m] || []).length, 0), clip: isClip.value }))

  // ---- the mode of the home: «Просто» (a beginner) or «Профи», remembered; a view only, it changes no field above
  const mode = ref<'easy' | 'pro'>(readMode())
  function setMode(m: 'easy' | 'pro') {
    mode.value = m
    if (m === 'easy') openStep.value = ''
    try { localStorage.setItem(MODE_KEY, m) } catch { /* private window */ }
  }

  // ---- the plan's view above the ribbon: the steps or the nodes the canvas will get; remembered, a view only
  const planView = ref<'steps' | 'nodes'>(readView())
  function setPlanView(v: 'steps' | 'nodes') {
    planView.value = v
    try { localStorage.setItem(VIEW_KEY, v) } catch { /* private window */ }
  }

  // ---- the plan's detailed view under its line (the ribbon with the facts, «Спрашивать меня», «Шаги | Узлы»): open
  // by default in «Профи», folded in «Просто»; the person's own toggle is remembered for each mode
  const openByMode = ref(readOpen())
  const planOpen = computed(() => openByMode.value[mode.value] ?? mode.value === 'pro')
  function togglePlan() {
    openByMode.value = { ...openByMode.value, [mode.value]: !planOpen.value }
    try { localStorage.setItem(OPEN_KEY, JSON.stringify(openByMode.value)) } catch { /* private window */ }
  }

  // ---- the six steps as the home sees them before the start, for the plan's line and the ribbon: ready (Library
  // actors - «Состав» comes done), off (the step does not run), stop (the studio stops there and asks: the estimate's
  // `stops_at`, the same rule the job follows), '' - it runs
  const castReady = computed(() => castIds.value.length > 0)
  const runsFlow = computed(() => flowRuns({ own: own.value, hero: hero.value, places: places.value, frames: frames.value, actors: castReady.value, run: est.value && est.value.what !== 'beat' ? est.value.run : null }))
  const stopsAt = computed(() => new Set(est.value && est.value.stops === stops.value ? est.value.stops_at || [] : []))
  const flowSt = computed(() => Object.fromEntries(FLOW_IDS.map((s) => [s,
    s === 'cast' && castReady.value ? 'ready' : !runsFlow.value[s] ? 'off' : stopsAt.value.has(s) ? 'stop' : ''])) as Record<FlowStep, '' | 'ready' | 'off' | 'stop'>)

  // ---- what an idea taken from «С чего начать» still needs given: its «give» chip is outlined until it is there
  const need = ref<'' | 'song' | 'photo'>('')
  // a song or a photo just given (not the one an idea of «С чего начать» waits for): a kind picked before that would
  // leave it out - «История» remembered from last week with a new song, «Песня → клип» with a new photo - goes, and the
  // box understands again (the twin of the actors' rule above; f.song, not the loaded song: no change on a page load)
  watch(() => !!f.song, (now, was) => { if (now && !was && need.value !== 'song' && dropsGiven(f.what, 'song')) set('what', '') })
  watch(() => !!f.autoPhoto, (now, was) => { if (now && !was && need.value !== 'photo' && dropsGiven(f.what, 'photo')) set('what', '') })
  watch(() => [!!song.value, !!photo.value], ([s, p]) => { if ((need.value === 'song' && s) || (need.value === 'photo' && p)) need.value = '' })

  // «Снять такой же»: nothing starts - the idea's words go to the field, its kind to «Получится» (a beat clip opens its
  // own form, as «Получится» does), its format, the nearest length the home has and its look (when the studio has it)
  // to the video's line; what it needs (a song, a photo) is asked for on its chip. The page scrolls back to the field.
  function takeIdea(x: Idea) {
    err.value = ''
    runErr.value = ''
    set('idea', ideaText(x))
    const actors = castIds.value.length
    if (x.kind === 'beat') { set('what', ''); panel.value = 'beat' }
    else {
      if (panel.value) panel.value = ''
      // a clip or a photo waits for its song / photo: the kind is kept and comes true when it is given
      const w: What = x.kind === 'clip' ? (actors || photo.value ? 'clip_hero' : 'clip') : x.kind === 'photo' ? 'story_start' : actors ? 'story_hero' : 'story'
      set('what', w === guessed.value && fits(w, has.value.song, has.value.photo, ideaText(x), actors) ? '' : w)
    }
    if (x.aspect) set('aspect', x.aspect)
    if (x.seconds > 0) {
      if (x.kind === 'clip' || x.kind === 'beat') set('autoLength', x.seconds <= 40 ? 's30' : x.seconds <= 90 ? 'best' : 'whole')
      set('seconds', LENGTHS.reduce((a, b) => (Math.abs(b - x.seconds) < Math.abs(a - x.seconds) ? b : a)))
    }
    if (!x.look) setChoice({ ...choice.value, look: AUTO })
    else if ([...L.looks, ...L.mine].some((l) => l.id === x.look)) setChoice({ ...choice.value, look: x.look })
    need.value = x.needs === 'song' && !song.value ? 'song' : x.needs === 'photo' && !photo.value ? 'photo' : ''
  }

  // ---- a song of the library as the song of this video (the same field a dropped file fills)
  function useSong(id: string) {
    err.value = ''
    set('song', id)   // the watcher on f.song loads it
    set('songFrom', 0)
  }

  // reactive(): the refs read as plain values (h.song, h.err) in the pieces, and h.err = '' writes through
  return reactive({
    f, set, t, choice, setChoice, song, loading, over, ideaEl, SOURCES, SRC_ICON, ACCEPT, err, upload, addFiles, fromInput, dragIn, dragOut, onDrop, dropSong,
    photo, empty, has, guessed, what, options, force, isClip, length, ownSecs, ownFrom, OWN, songSecs, CLIP_LENGTHS, ask, audio, head, listen, seek, onTime,
    own, hero, frames, places, forced, toggle, videoId, setModel, aspect, runErr, busy, ready, usesPhoto, est, job, showBar, make, stops, setStops,
    openStep, toggleStep, canvasBusy, openCanvas, photoRole, setPhotoRole, panel, openPanel, manualName, manualSecs, openManual, mode, setMode, planView, setPlanView, quality, useSong,
    planOpen, togglePlan, castReady, runsFlow, flowSt, need, takeIdea, songNote, clash, proHidden,
    MAX_CAST, actors, actorsState, loadActors, cast, castIds, castNote, castClipNote, actorOk, actorFace, actorsFor, pickActor, dropActor, say, photoNote, whatName, whatSub,
    MAX_ITEMS, itemsAll, itemsState, loadItemsList, itemIds, chosenItems, itemOk, itemPic, itemKind, itemsFor, pickItem, dropItem,
  })
}

export type Home = UnwrapNestedRefs<ReturnType<typeof useHome>>
const KEY: InjectionKey<Home> = Symbol('home')
export const provideHome = (h: Home) => provide(KEY, h)
export const injectHome = () => inject(KEY) as Home
