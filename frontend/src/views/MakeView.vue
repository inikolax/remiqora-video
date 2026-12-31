<script setup lang="ts">
// «Собрать граф» (#/make, linked from the lab only): one form -> a canvas graph (POST /api/graphs/build), like an
// «app» on top of a graph. «Что снимаем» picks the kind; the fields below follow it. «Собрать граф» opens the new
// graph's canvas; «Снять» builds it and queues «Снять всё» when the graph has no writer (a writer's graph is written
// and laid out on the canvas first - there is no run-the-whole-graph job). The form is its own state (kept in the
// browser), separate from the home's; the home's actor and item lists (ActorRows / ItemRows) are reused through a
// small adapter in place of the home's state. No LLM call here except the one «Собрать граф» queues for a hero in words.
// The page: a main column of four numbered sections (what, about, who and what is in the frame, how it looks; the rarely
// changed settings folded in «Ещё настройки») and a sticky side panel «Что получится» - the graph to be built drawn small,
// the chosen settings, the GPU time and the two buttons (a bottom bar on a phone).
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import Icon from '../components/Icon.vue'
import LookPick from '../components/LookPick.vue'
import ModelPick from '../components/ModelPick.vue'
import LoraSet, { type PicLoras, type Pick } from '../components/LoraSet.vue'
import ActorRows from '../components/home/ActorRows.vue'
import ItemRows from '../components/home/ItemRows.vue'
import { api, post } from '../lib/api'
import { type Actor, type Song, faceUrl, listActors, listSongs } from '../lib/library'
import { type Item, type ItemKind, MAX_ITEMS, itemPhoto, kindLabel, loadItems } from '../lib/items'
import { S, banner, defaultVideo, videoModel } from '../lib/store'
import { STEP_COLOR, nodeStep } from '../lib/flow'
import { typeTitle } from '../lib/graphDoc'
import { mins } from '../lib/format'
import { onShelf, gpuName, gpuTime, type GalleryTpl } from '../lib/tplGallery'
import { AUTO, type LookChoice } from '../lib/looks'
import { GENRES, HERO_PRESETS } from '../lib/beat'
import { LENGTHS } from '../lib/consts'
import { provideHome } from '../lib/useHome'

const { t, locale } = useI18n()
const router = useRouter()

type Kind = 'story' | 'clip' | 'beat' | 'film' | 'series' | 'template'
const KINDS: Kind[] = ['story', 'clip', 'beat', 'film', 'series', 'template']
const KIND_ICON: Record<Kind, string> = { story: 'quill', clip: 'music', beat: 'wave', film: 'film', series: 'reel', template: 'nodes' }
type HeroIn = { by: 'actor' | 'photo' | 'words'; actor: string; photo: { name: string; url: string } | null; text: string; kind: string }
const KEY = 'rv.make.v1'
const blank = () => ({
  kind: 'story' as Kind, idea: '', name: '', script: '', world: '', characters: '', seriesTpl: 'series-episode',
  actors: [] as string[], photo: null as { name: string; url: string } | null, photoRole: 'hero' as 'hero' | 'start',
  heroText: '', heroKind: 'person', items: [] as string[],
  song: '', piece: 'whole', from: 0, secs: 30,
  heroPreset: 'chrome', heroOwn: false, genre: 'auto',
  look: { delivery: AUTO, look: AUTO, look_own: '' } as LookChoice, seconds: 30, mode: 'auto', music: '',
  aspect: '16:9', quality: 'final', video: '', loras: [] as Pick[], pics: {} as PicLoras,
  template: '', fill: {} as Record<string, any>,
})
function read() {
  try { return { ...blank(), ...JSON.parse(localStorage.getItem(KEY) || '{}') } } catch { return blank() }
}
const F = reactive(read())
watch(F, () => { try { localStorage.setItem(KEY, JSON.stringify({ ...F, fill: {} })) } catch { /* private window */ } }, { deep: true })

const has = computed(() => ({
  cast: ['story', 'clip', 'film', 'series'].includes(F.kind), items: ['story', 'clip', 'film', 'template'].includes(F.kind),
  song: ['clip', 'beat'].includes(F.kind), seconds: ['story', 'film', 'series'].includes(F.kind), idea: F.kind !== 'template',
}))
const maxCast = computed(() => (F.kind === 'clip' ? 1 : 3))

// ---- the Library: actors, items, songs (loaded once)
const actors = ref<Actor[]>([])
const actorsState = ref<'' | 'loading' | 'error'>('')
const itemsAll = ref<Item[]>([])
const itemKinds = ref<ItemKind[]>([])
const itemsState = ref<'' | 'loading' | 'error'>('')
const songs = ref<Song[]>([])
const actorOk = (a: Actor) => !!a.has_photo || ['face', 'ref', 'photo'].some((k) => a.images?.[k] != null)
const actorFace = (a: Actor) => faceUrl(a) || (a.images?.ref != null ? `/api/actors/${a.id}/image/ref?v=${a.images.ref}` : '')
const itemOk = (a: Item) => a.images?.photo != null
// the home's actor / item lists read these few fields of the home's state: the same, from this form
provideHome(reactive({
  actorsState, actors, actorOk, actorFace, castIds: computed(() => F.actors),
  itemsState, itemsAll, itemOk, itemIds: computed(() => F.items), itemPic: (a: Item) => itemPhoto(a), itemKind: (k: string) => kindLabel(itemKinds.value, k),
}) as any)
async function loadActors() {
  if (actorsState.value === 'loading' || actors.value.length) return
  actorsState.value = 'loading'
  try { actors.value = await listActors(); actorsState.value = '' } catch { actorsState.value = 'error' }
}
async function loadItemsList() {
  if (itemsState.value === 'loading' || itemsAll.value.length) return
  itemsState.value = 'loading'
  try { const r = await loadItems(); itemsAll.value = r.items; itemKinds.value = r.kinds; itemsState.value = '' } catch { itemsState.value = 'error' }
}
async function loadSongs() { try { songs.value = await listSongs() } catch (e) { banner((e as Error).message) } }
const actorOf = (id: string) => actors.value.find((a) => a.id === id)
const itemOf = (id: string) => itemsAll.value.find((a) => a.id === id)

// ---- the pickers' lists, opened in place
const open = ref<'' | 'actor' | 'item' | string>('')
const q = ref('')
const toggleList = (w: string) => { q.value = ''; open.value = open.value === w ? '' : w; if (w === 'item') loadItemsList(); else loadActors() }
const actorsFor = computed(() => actors.value.filter((a) => !q.value.trim() || (a.name || '').toLowerCase().includes(q.value.trim().toLowerCase())))
const itemsFor = computed(() => itemsAll.value.filter((a) => !q.value.trim() || (a.name || '').toLowerCase().includes(q.value.trim().toLowerCase())))
const note = ref('')
function pickActor(a: Actor) {
  note.value = ''
  if (F.actors.includes(a.id)) return
  if (!actorOk(a)) { note.value = t('make.noPhotoActor', { name: a.name }); return }
  if (F.actors.length >= maxCast.value) { note.value = F.kind === 'clip' ? t('make.clipOne') : t('make.actorsFull', { n: maxCast.value }); return }
  F.actors = [...F.actors, a.id]
  open.value = ''
}
function pickItem(a: Item) {
  note.value = ''
  if (F.items.includes(a.id)) return
  if (!itemOk(a)) { note.value = t('make.noPhotoItem', { name: a.name }); return }
  if (F.items.length >= MAX_ITEMS) { note.value = t('make.itemsFull', { n: MAX_ITEMS }); return }
  F.items = [...F.items, a.id]
  open.value = ''
}

// ---- uploads: a photo (POST /api/frames), a song (POST /api/songs)
const uploading = ref(0)
async function upFile(file: File, url: string) {
  const fd = new FormData()
  fd.append('file', file)
  uploading.value++
  try { return await api<any>(url, { method: 'POST', body: fd }) } catch (e) { err.value = (e as Error).message; return null } finally { uploading.value-- }
}
const fileOf = (e: Event) => { const el = e.target as HTMLInputElement; const f = el.files?.[0]; el.value = ''; return f }
async function upPhoto(e: Event, put: (v: { name: string; url: string }) => void) { const f = fileOf(e); if (f) { const r = await upFile(f, '/api/frames'); if (r) put(r) } }
async function upVideo(e: Event, put: (v: { name: string; from_video: string }) => void) { const f = fileOf(e); if (f) { const r = await upFile(f, '/api/frames/footage'); if (r) put(r) } }
async function upSong(e: Event, put: (id: string) => void) {
  const f = fileOf(e)
  if (!f) return
  const r = await upFile(f, '/api/songs')
  if (r) { put(r.id); loadSongs() }
}
const songLen = computed(() => songs.value.find((s) => s.id === F.song)?.duration || 0)

// ---- «Из шаблона»: the templates and the inputs of the one picked
type Input = { node: string; type: string; title: string; expects: 'text' | 'song' | 'photo' | 'video' | 'item' | 'hero'; filled: boolean; optional: boolean; example?: string }
const tpls = ref<GalleryTpl[]>([])
// the list to choose from: ready graphs (no pieces, no hidden ones) and whatever is chosen already
const pickable = computed(() => tpls.value.filter((x) => onShelf(x, 'graph') || x.id === F.template))
const tplInfo = ref<{ inputs: Input[]; writer: boolean; about: string } | null>(null)
async function loadTpls(again = false) { if (!tpls.value.length || again) try { tpls.value = await api<GalleryTpl[]>('/api/graph/templates') } catch (e) { banner((e as Error).message) } }
watch(locale, () => loadTpls(true))   // the built-in templates have an English twin
const heroIn = (id: string): HeroIn => (F.fill[id] ||= { by: 'actor', actor: '', photo: null, text: '', kind: 'person' })
watch(() => [F.kind, F.template], async () => {
  tplInfo.value = null
  if (F.kind !== 'template') return
  loadTpls()
  if (!F.template) return
  F.fill = {}
  try {
    tplInfo.value = await api(`/api/graph/templates/${encodeURIComponent(F.template)}/inputs`)
    for (const x of tplInfo.value!.inputs) if (x.expects === 'hero') { heroIn(x.node); loadActors() } else if (x.expects === 'song') loadSongs(); else if (x.expects === 'item') loadItemsList()
  } catch (e) { err.value = (e as Error).message }
}, { immediate: true })
const fillOut = () => Object.fromEntries((tplInfo.value?.inputs || []).flatMap((x): [string, any][] => {
  const v = F.fill[x.node]
  if (x.expects === 'text') return v && String(v).trim() ? [[x.node, String(v)]] : []
  if (x.expects === 'photo' || x.expects === 'video') return v?.name ? [[x.node, v.name]] : []
  if (x.expects === 'song' || x.expects === 'item') return v ? [[x.node, v]] : []
  const h = v as HeroIn | undefined
  if (!h) return []
  if (h.by === 'actor') return h.actor ? [[x.node, { actor: h.actor }]] : []
  if (h.by === 'photo') return h.photo ? [[x.node, { photo: h.photo.name }]] : []
  return h.text.trim() ? [[x.node, { text: h.text.trim(), kind: h.kind }]] : []
}))

// ---- what the page says about «Снять»: a writer's graph is written on the canvas first
const writes = computed(() => (F.kind === 'template' ? !!tplInfo.value?.writer : true))

// ---- the request
const err = ref('')
const busy = ref<'' | 'build' | 'shoot'>('')
const songPiece = () => (F.piece === 'own' ? { length: 'own', start: F.from, seconds: F.secs } : F.piece === 's30' ? { length: 'best', seconds: 30 } : { length: F.piece })
function body(shoot: boolean) {
  const b: Record<string, any> = { kind: F.kind, name: F.name.trim(), quality: F.quality, video_model: F.video || '', shoot,
    delivery: F.look.delivery, look: F.look.look, look_own: F.look.look_own, model: S.llm || null,
    loras: F.kind === 'beat' ? [] : F.loras, pic_loras: F.pics, aspect: F.kind === 'beat' ? '9:16' : F.aspect }
  if (has.value.idea) b.idea = F.idea.trim()
  if (has.value.cast) {
    if (F.actors.length) b.actors = F.kind === 'clip' ? F.actors.slice(0, 1) : F.actors
    if (F.photo) { b.photo = F.photo.name; b.photo_role = F.kind === 'story' || F.kind === 'film' ? F.photoRole : 'hero' }
    if (F.heroText.trim() && F.kind !== 'clip') { b.hero_text = F.heroText.trim(); b.hero_kind = F.heroKind }
  }
  if (has.value.items && F.items.length) b.items = F.items
  if (has.value.song) { b.song = F.song || null; if (F.kind === 'clip') Object.assign(b, songPiece()) }
  if (has.value.seconds) b.seconds = F.seconds
  if (F.kind === 'story') { b.mode = F.mode; b.music = F.music.trim() }
  if (F.kind === 'film') b.music = F.music.trim()
  if (F.kind === 'beat') Object.assign(b, { length: 'drop', hero_preset: F.heroPreset, hero_own: F.heroOwn, hero_text: F.heroText.trim(), genre: F.genre })
  if (F.kind === 'series') Object.assign(b, { template: F.seriesTpl, script: F.script.trim(), world: F.world.trim(), characters: F.characters.trim() })
  if (F.kind === 'template') Object.assign(b, { template: F.template, fill: fillOut() })
  return b
}
async function go(shoot: boolean) {
  if (busy.value || uploading.value) return
  err.value = ''
  busy.value = shoot ? 'shoot' : 'build'
  try {
    const r = await post('/api/graphs/build', body(shoot))
    for (const j of [r.job, r.hero_job]) if (j?.id) S.jobs = [...S.jobs, j]
    if (r.hero_job) banner(t('make.heroQueued'), 'info')
    if (r.hero_error) banner(r.hero_error)
    if (shoot) {
      if (r.job) banner(t('make.queued'), 'info')
      else if (r.run_error) banner(String(r.run_error), 'info')
    }
    router.push(`/g/${r.project}`)
  } catch (e) { err.value = (e as Error).message; busy.value = '' }
}

// ---- «?»: its own text right under the field (intro line + list)
const helpOpen = ref('')
const helpOf = (k: string) => ({ intro: t(`make.help.${k}.intro`), list: [0, 1, 2, 3, 4].map((i) => t(`make.help.${k}.list[${i}]`)).filter((x) => x && !x.startsWith('make.')) })
const lengthLabel = (s: number) => (s >= 60 ? t('make.min', { n: s / 60 }) : t('make.s', { n: s }))

// ---- «Ещё настройки»: folded by default, its state kept in the browser
const MORE_KEY = 'rv.make.more.v1'
const moreOpen = ref((() => { try { return localStorage.getItem(MORE_KEY) === '1' } catch { return false } })())
function toggleMore() {
  moreOpen.value = !moreOpen.value
  try { localStorage.setItem(MORE_KEY, moreOpen.value ? '1' : '0') } catch { /* private window */ }
}

// ---- «Что получится»: the graph to be built, drawn small (layers top to bottom). A story / a clip is the home's canvas
// (graph_io.from_home: inputs -> writer; its scenes and montage come with «Развернуть в сцены», drawn dashed); the other
// kinds are templates, drawn from the server's digest of them (`mini`, graph_io.digest), as the home's template cards are.
type Cell = { type: string; n: number; later?: boolean }
const tplId = computed(() => ({ beat: 'beat-clip', film: 'film', series: F.seriesTpl, template: F.template } as Record<string, string>)[F.kind] || '')
const tplOf = computed(() => tpls.value.find((x) => x.id === tplId.value) || null)
const scheme = computed<Cell[][]>(() => {
  if (F.kind !== 'story' && F.kind !== 'clip') return (tplOf.value?.mini || []) as Cell[][]
  const clip = F.kind === 'clip'
  const ins: Cell[] = clip ? [{ type: 'song', n: 1 }, { type: 'idea', n: 1 }] : [{ type: 'idea', n: 1 }]
  const heroes = clip ? Math.min(1, F.actors.length + (F.photo ? 1 : 0))
    : F.actors.length || (F.photo && F.photoRole === 'hero' ? 1 : 0) || (F.heroText.trim() ? 1 : 0)
  if (heroes) ins.push({ type: 'hero', n: heroes })
  if (!clip && F.photo && F.photoRole === 'start' && !F.actors.length) ins.push({ type: 'photo', n: 1 })
  if (F.items.length) ins.push({ type: 'item', n: F.items.length })
  return [ins, [{ type: clip ? 'clip_writer' : 'writer', n: 1 }], [{ type: 'scene', n: 0, later: true }], [{ type: 'montage', n: 1, later: true }]]
})
const cellColor = (c: Cell) => { const s = c.type === 'scene' ? 'shoot' : nodeStep(c.type); return s ? STEP_COLOR[s] : '#8a8a9b' }
const cellLabel = (c: Cell) => (c.later && c.type === 'scene' ? t('make.scenes') : `${typeTitle(c.type)}${c.n > 1 ? ` ×${c.n}` : ''}`)
const hasLater = computed(() => scheme.value.some((col) => col.some((c) => c.later)))

// the video's length: a clip's piece of its song, else the chosen length; 0 when unknown (a beat clip: the drop)
const runSecs = computed(() => {
  if (F.kind === 'clip') return F.piece === 'whole' ? songLen.value : F.piece === 'best' ? Math.min(60, songLen.value || 60) : F.piece === 's30' ? 30 : F.secs
  return has.value.seconds ? F.seconds : 0
})
// GPU time: the model's speed × the length, as the model cards say it; a template without a length - the gallery's figure
const estimate = computed(() => {
  const m = videoModel(F.video || defaultVideo())
  const sp = m?.speed?.[F.quality] ?? m?.speed?.draft
  if (sp && runSecs.value) return `≈ ${mins(sp * runSecs.value)}`
  const tp = tplOf.value
  const v = tp ? gpuTime(tp, F.video) : null
  if (!v) return ''
  const s = v.total < 60 ? t('tplg.under') : mins(v.total)
  return v.perScene ? t('tplg.timeScene', { t: s }) : t('tplg.time', { t: s })
})
const songTitle = computed(() => songs.value.find((s) => s.id === F.song)?.title || '')
const castLine = computed(() => {
  if (F.kind === 'beat') return F.heroOwn ? (F.heroText.trim() || t('make.beatOwn')) : t(`beat.hero.${F.heroPreset}`)
  if (!has.value.cast) return ''
  const names = F.actors.map((id: string) => actorOf(id)?.name || id)
  if (F.photo) names.push(t('make.sumPhoto'))
  if (!names.length && F.heroText.trim() && F.kind !== 'clip') names.push(F.heroText.trim())
  return names.join(', ')
})
const summary = computed(() => {
  const out: { k: string; v: string }[] = []
  if (has.value.song) out.push({ k: t('make.song'), v: songTitle.value || t('make.sumNone') })
  if (F.kind === 'template' && tplOf.value) out.push({ k: t('make.tpl'), v: tplOf.value.name })
  if (F.kind === 'beat') out.push({ k: t('make.length'), v: t('make.sumDrop') })
  else if (F.kind === 'clip') out.push({ k: t('make.length'), v: F.piece === 'whole' && !songLen.value ? t('make.pieceK.whole') : F.piece === 'best' ? t('make.pieceK.best') : lengthLabel(Math.round(runSecs.value)) })
  else if (has.value.seconds) out.push({ k: t('make.length'), v: lengthLabel(F.seconds) })
  if (F.kind === 'beat' || has.value.cast) out.push({ k: t('make.sumCast'), v: castLine.value || t('make.sumNone') })
  if (has.value.items && F.items.length) out.push({ k: t('make.sumItems'), v: String(F.items.length) })
  out.push({ k: t('make.aspect'), v: F.kind === 'beat' ? '9:16' : F.aspect })
  out.push({ k: t('make.model'), v: `${videoModel(F.video || defaultVideo())?.short || F.video || '—'} · ${t(`make.qK.${F.quality}`)}` })
  return out
})
const gpuTitle = computed(() => t('make.gpuTitle', { gpu: gpuName() || t('tplg.thisGpu') }))

onMounted(() => {
  loadTpls()
  if (F.actors.length || F.kind === 'template') loadActors()
  if (F.items.length) loadItemsList()
  loadSongs()
  if (!F.video) F.video = defaultVideo()
})
</script>


<template>
  <div class="mk">
    <header class="mk-head">
      <h1>{{ t('make.title') }} <em class="exp-tag">{{ t('header.experimental') }}</em></h1>
      <p>{{ t('make.lead') }}</p>
    </header>

    <div class="mk-layout">
      <div class="mk-main">
        <!-- 1 · the kind -->
        <section class="mk-sec">
          <div class="mk-sh"><span class="mk-n" aria-hidden="true">1</span><h2>{{ t('make.what') }}</h2>
            <button type="button" class="q" :aria-expanded="helpOpen === 'kind'" :title="t('make.helpQ')" @click="helpOpen = helpOpen === 'kind' ? '' : 'kind'">?</button></div>
          <div v-if="helpOpen === 'kind'" class="mk-help"><p>{{ helpOf('kind').intro }}</p><ul><li v-for="x in helpOf('kind').list" :key="x">{{ x }}</li></ul></div>
          <div class="mk-kinds" role="radiogroup" :aria-label="t('make.what')">
            <button v-for="k in KINDS" :key="k" type="button" role="radio" class="mk-kind" :class="{ on: F.kind === k }" :aria-checked="F.kind === k" @click="F.kind = k; err = ''">
              <span class="mk-kic"><Icon :name="KIND_ICON[k]" :size="20" /></span>
              <span class="mk-kt"><b>{{ t(`make.kind.${k}`) }}</b><small>{{ t(`make.kindSub.${k}`) }}</small></span>
            </button>
          </div>
        </section>

        <!-- 2 · about: the template and its inputs, or the song and the idea (a series' own screenplay and bible) -->
        <section class="mk-sec">
          <div class="mk-sh"><span class="mk-n" aria-hidden="true">2</span><h2>{{ F.kind === 'template' ? t('make.secTpl') : t('make.secAbout') }}</h2>
            <button v-if="F.kind === 'template'" type="button" class="q" :aria-expanded="helpOpen === 'tpl'" :title="t('make.helpQ')" @click="helpOpen = helpOpen === 'tpl' ? '' : 'tpl'">?</button></div>

          <template v-if="F.kind === 'template'">
            <div v-if="helpOpen === 'tpl'" class="mk-help"><p>{{ helpOf('tpl').intro }}</p><ul><li v-for="x in helpOf('tpl').list" :key="x">{{ x }}</li></ul></div>
            <label class="mk-lbl" for="mk-tpl">{{ t('make.tpl') }}</label>
            <select id="mk-tpl" v-model="F.template" class="mk-in">
              <option value="">{{ tpls.length ? t('make.tplPick') : t('make.tplLoading') }}</option>
              <option v-for="x in pickable" :key="x.id" :value="x.id">{{ x.name }}</option>
            </select>
            <p v-if="tplInfo?.about" class="mk-mu">{{ tplInfo.about }}</p>
            <template v-if="tplInfo">
              <p v-if="!tplInfo.inputs.length" class="mk-mu">{{ t('make.tplNone') }}</p>
              <div v-for="x in tplInfo.inputs" :key="x.node" class="mk-field">
                <div class="mk-lbl">{{ x.title }} <small v-if="x.optional" class="mk-mu">· {{ t('make.tplOptional') }}</small>
                  <small v-else-if="!x.filled" class="mk-mu">· {{ t('make.tplNeeded') }}</small></div>
                <textarea v-if="x.expects === 'text'" v-model="F.fill[x.node]" class="mk-in" rows="3" :placeholder="x.example || ''" />
                <p v-if="x.expects === 'text' && x.filled" class="mk-mu">{{ t('make.tplExample') }}</p>
                <div v-if="x.expects === 'photo'" class="mk-row">
                  <img v-if="F.fill[x.node]?.url" :src="F.fill[x.node].url" class="mk-thumb" alt="">
                  <label class="chip"><Icon name="image" :size="16" />{{ t('make.addPhoto') }}<input type="file" accept="image/png,image/jpeg,image/webp" hidden @change="upPhoto($event, (v) => (F.fill[x.node] = v))"></label>
                  <button v-if="F.fill[x.node]" type="button" class="ghost" @click="F.fill[x.node] = null">✕</button>
                </div>
                <div v-if="x.expects === 'video'" class="mk-row">
                  <span v-if="F.fill[x.node]" class="mk-mu">{{ F.fill[x.node].from_video }}</span>
                  <label class="chip"><Icon name="camera" :size="16" />{{ t('make.addVideo') }}<input type="file" accept="video/*,.mp4,.m4v,.mov,.webm,.mkv" hidden @change="upVideo($event, (v) => (F.fill[x.node] = v))"></label>
                  <button v-if="F.fill[x.node]" type="button" class="ghost" @click="F.fill[x.node] = null">✕</button>
                </div>
                <div v-if="x.expects === 'song'" class="mk-row">
                  <select v-model="F.fill[x.node]" class="mk-in"><option :value="undefined">{{ songs.length ? t('make.songPick') : t('make.songNone') }}</option>
                    <option v-for="s in songs" :key="s.id" :value="s.id">{{ s.title }}</option></select>
                  <label class="chip"><Icon name="music" :size="16" />{{ t('make.songUpload') }}<input type="file" accept="audio/*,.mp3,.wav,.m4a,.flac,.ogg" hidden @change="upSong($event, (id) => (F.fill[x.node] = id))"></label>
                </div>
                <div v-if="x.expects === 'item'" class="mk-row">
                  <img v-if="itemOf(F.fill[x.node])" :src="itemPhoto(itemOf(F.fill[x.node])!)" class="mk-thumb" alt="">
                  <select v-model="F.fill[x.node]" class="mk-in" :aria-label="x.title"><option :value="undefined">{{ t(itemsState === 'loading' ? 'make.itemLoading' : itemsState === 'error' ? 'make.itemError' : itemsAll.length ? 'make.itemPick' : 'make.itemNone') }}</option>
                    <option v-for="a in itemsAll" :key="a.id" :value="a.id" :disabled="!itemOk(a)">{{ itemOk(a) ? a.name : t('make.noPhotoItem', { name: a.name }) }}</option></select>
                  <a v-if="!itemsAll.length && !itemsState" class="chip" href="#/library/items/new"><Icon name="plus" :size="16" />{{ t('items.node.add') }}</a>
                </div>
                <div v-if="x.expects === 'hero'" class="mk-hero">
                  <div class="chips">
                    <button v-for="b in (['actor', 'photo', 'words'] as const)" :key="b" type="button" class="chip" :class="{ on: heroIn(x.node).by === b }" @click="heroIn(x.node).by = b">{{ t(`make.heroBy.${b}`) }}</button>
                  </div>
                  <select v-if="heroIn(x.node).by === 'actor'" v-model="heroIn(x.node).actor" class="mk-in">
                    <option value="">{{ t('make.actorPick') }}</option>
                    <option v-for="a in actors" :key="a.id" :value="a.id" :disabled="!actorOk(a)">{{ a.name }}</option></select>
                  <div v-else-if="heroIn(x.node).by === 'photo'" class="mk-row">
                    <img v-if="heroIn(x.node).photo" :src="heroIn(x.node).photo!.url" class="mk-thumb" alt="">
                    <label class="chip"><Icon name="image" :size="16" />{{ t('make.addPhoto') }}<input type="file" accept="image/png,image/jpeg,image/webp" hidden @change="upPhoto($event, (v) => (heroIn(x.node).photo = v))"></label>
                  </div>
                  <template v-else>
                    <input v-model="heroIn(x.node).text" class="mk-in" :placeholder="t('make.heroWordsPh')">
                    <p class="mk-mu">{{ t('make.heroWordsNote') }}</p>
                  </template>
                </div>
              </div>
            </template>
          </template>

          <template v-else>
            <!-- the song first for a clip / a beat clip: the idea follows it -->
            <div v-if="has.song" class="mk-song">
              <div class="mk-lbl"><Icon name="music" :size="16" />{{ t('make.song') }}</div>
              <div class="mk-row">
                <select v-model="F.song" class="mk-in"><option value="">{{ songs.length ? t('make.songPick') : t('make.songNone') }}</option>
                  <option v-for="s in songs" :key="s.id" :value="s.id">{{ s.title }}</option></select>
                <label class="chip"><Icon name="plus" :size="16" />{{ t('make.songUpload') }}<input type="file" accept="audio/*,.mp3,.wav,.m4a,.flac,.ogg" hidden @change="upSong($event, (id) => (F.song = id))"></label>
              </div>
              <template v-if="F.kind === 'clip'">
                <div class="mk-lbl mk-sub">{{ t('make.piece') }}</div>
                <div class="chips">
                  <button v-for="p in ['whole', 'best', 's30', 'own']" :key="p" type="button" class="chip" :class="{ on: F.piece === p }" @click="F.piece = p">{{ t(`make.pieceK.${p}`) }}</button>
                  <template v-if="F.piece === 'own'">
                    <input v-model.number="F.secs" class="mk-num" type="number" min="5" :max="songLen || 600" :aria-label="t('make.long')"><span class="mk-mu">{{ t('make.long') }}</span>
                    <input v-model.number="F.from" class="mk-num" type="number" min="0" :max="songLen || 600" :aria-label="t('make.from')"><span class="mk-mu">{{ t('make.from') }}</span>
                  </template>
                </div>
              </template>
            </div>
            <label class="mk-lbl" for="mk-idea">{{ t('make.idea') }}</label>
            <input v-if="F.kind === 'clip' || F.kind === 'beat'" id="mk-idea" v-model="F.idea" class="mk-in mk-big" :placeholder="t(`make.ideaPh.${F.kind}`)">
            <textarea v-else id="mk-idea" v-model="F.idea" class="mk-in mk-big" rows="5" :placeholder="t(`make.ideaPh.${F.kind}`)" />
            <template v-if="F.kind === 'series'">
              <div class="mk-lbl mk-sub">{{ t('make.seriesLook') }}</div>
              <div class="chips">
                <button type="button" class="chip" :class="{ on: F.seriesTpl === 'series-episode' }" @click="F.seriesTpl = 'series-episode'">{{ t('make.live') }}</button>
                <button type="button" class="chip" :class="{ on: F.seriesTpl === 'series-cartoon' }" @click="F.seriesTpl = 'series-cartoon'">{{ t('make.cartoon') }}</button>
              </div>
              <label class="mk-lbl mk-sub" for="mk-script">{{ t('make.script') }}</label>
              <textarea id="mk-script" v-model="F.script" class="mk-in" rows="5" :placeholder="t('make.scriptPh')" />
              <div class="mk-two">
                <div><label class="mk-lbl" for="mk-world">{{ t('make.world') }}</label><textarea id="mk-world" v-model="F.world" class="mk-in" rows="2" :placeholder="t('make.worldPh')" /></div>
                <div><label class="mk-lbl" for="mk-chars">{{ t('make.characters') }}</label><textarea id="mk-chars" v-model="F.characters" class="mk-in" rows="2" :placeholder="t('make.charactersPh')" /></div>
              </div>
            </template>
          </template>
        </section>

        <!-- 3 · who and what is in the frame: Library actors, a photo, the hero in words, Library items; a beat clip's faceless hero -->
        <section v-if="has.cast || has.items || F.kind === 'beat'" class="mk-sec">
          <div class="mk-sh"><span class="mk-n" aria-hidden="true">3</span><h2>{{ t('make.secCast') }}</h2>
            <button v-if="has.cast" type="button" class="q" :aria-expanded="helpOpen === 'who'" :title="t('make.helpQ')" @click="helpOpen = helpOpen === 'who' ? '' : 'who'">?</button></div>
          <div v-if="helpOpen === 'who' && has.cast" class="mk-help"><p>{{ helpOf('who').intro }}</p><ul><li v-for="x in helpOf('who').list" :key="x">{{ x }}</li></ul></div>

          <template v-if="F.kind === 'beat'">
            <div class="mk-lbl">{{ t('make.beatHero') }}</div>
            <div class="chips">
              <button v-for="p in HERO_PRESETS" :key="p" type="button" class="chip" :class="{ on: !F.heroOwn && F.heroPreset === p }" @click="F.heroOwn = false; F.heroPreset = p">{{ t(`beat.hero.${p}`) }}</button>
              <button type="button" class="chip" :class="{ on: F.heroOwn }" @click="F.heroOwn = true">{{ t('make.beatOwn') }}</button>
            </div>
            <input v-model="F.heroText" class="mk-in" :placeholder="t('make.heroWordsPh')" :aria-label="t('make.beatOwn')">
          </template>

          <div v-if="has.cast" class="mk-group">
            <div class="mk-lbl"><Icon name="user" :size="16" />{{ t('make.who') }}</div>
            <div class="chips">
              <span v-for="id in F.actors" :key="id" class="chip on">
                <img v-if="actorOf(id) && actorFace(actorOf(id)!)" :src="actorFace(actorOf(id)!)" class="mk-face" alt="">{{ actorOf(id)?.name || id }}
                <button type="button" class="mk-x" :aria-label="'✕'" @click="F.actors = F.actors.filter((x: string) => x !== id)">✕</button></span>
              <button type="button" class="chip" :aria-expanded="open === 'actor'" @click="toggleList('actor')"><Icon name="users" :size="16" />{{ t('make.addActor') }}</button>
              <label class="chip"><Icon name="image" :size="16" />{{ t('make.addPhoto') }}<input type="file" accept="image/png,image/jpeg,image/webp" hidden @change="upPhoto($event, (v) => (F.photo = v))"></label>
            </div>
            <div v-if="open === 'actor'" class="mk-pop">
              <input v-model="q" class="mk-in" :placeholder="t('make.actors')">
              <ActorRows :items="actorsFor" idp="mk-act" note @pick="pickActor" />
            </div>
            <p v-if="note" class="mk-note">{{ note }}</p>
            <div v-if="F.photo" class="mk-row">
              <img :src="F.photo.url" class="mk-thumb" alt="">
              <template v-if="F.kind === 'story' || F.kind === 'film'">
                <span class="mk-mu">{{ t('make.photoRole') }}</span>
                <button type="button" class="chip" :class="{ on: F.photoRole === 'hero' }" @click="F.photoRole = 'hero'">{{ t('make.roleHero') }}</button>
                <button type="button" class="chip" :class="{ on: F.photoRole === 'start' }" @click="F.photoRole = 'start'">{{ t('make.roleStart') }}</button>
              </template>
              <button type="button" class="ghost" @click="F.photo = null">{{ t('make.dropPhoto') }}</button>
            </div>
            <template v-if="F.kind !== 'clip' && !F.actors.length">
              <label class="mk-lbl mk-sub" for="mk-hw">{{ t('make.heroWords') }}</label>
              <div class="mk-row">
                <input id="mk-hw" v-model="F.heroText" class="mk-in" :placeholder="t('make.heroWordsPh')">
                <select v-model="F.heroKind" class="mk-in mk-narrow" :aria-label="t('make.heroWords')"><option v-for="k in ['person', 'animal', 'robot', 'creature']" :key="k" :value="k">{{ t(`make.heroKind.${k}`) }}</option></select>
              </div>
              <p v-if="F.heroText.trim()" class="mk-mu">{{ t('make.heroWordsNote') }}</p>
            </template>
          </div>

          <div v-if="has.items" class="mk-group">
            <div class="mk-lbl"><Icon name="box" :size="16" />{{ t('make.whatIn') }}</div>
            <div class="chips">
              <span v-for="id in F.items" :key="id" class="chip on">
                <img v-if="itemOf(id) && itemPhoto(itemOf(id)!)" :src="itemPhoto(itemOf(id)!)" class="mk-face" alt="">{{ itemOf(id)?.name || id }}
                <button type="button" class="mk-x" :aria-label="'✕'" @click="F.items = F.items.filter((x: string) => x !== id)">✕</button></span>
              <button type="button" class="chip" :aria-expanded="open === 'item'" @click="toggleList('item')"><Icon name="box" :size="16" />{{ t('make.addItem') }}</button>
            </div>
            <div v-if="open === 'item'" class="mk-pop">
              <input v-model="q" class="mk-in" :placeholder="t('make.items')">
              <ItemRows :items="itemsFor" idp="mk-item" note @pick="pickItem" />
            </div>
          </div>
        </section>

        <!-- 4 · how it looks: the frequent choices as chips; quality, model, LoRA, music, name folded -->
        <section class="mk-sec">
          <div class="mk-sh"><span class="mk-n" aria-hidden="true">{{ has.cast || has.items || F.kind === 'beat' ? 4 : 3 }}</span><h2>{{ t('make.video') }}</h2></div>
          <div class="mk-grid">
            <span class="mk-gl">{{ t('make.look') }}</span><div><LookPick v-model="F.look" :video="F.video" /></div>
            <template v-if="has.seconds">
              <span class="mk-gl">{{ t('make.length') }}</span>
              <div class="chips"><button v-for="s in LENGTHS" :key="s" type="button" class="chip mk-c" :class="{ on: F.seconds === s }" @click="F.seconds = s">{{ lengthLabel(s) }}</button></div>
            </template>
            <template v-if="F.kind === 'story'">
              <span class="mk-gl">{{ t('make.mode') }}</span>
              <div class="chips"><button v-for="m in ['auto', 'one', 'several', 'none']" :key="m" type="button" class="chip mk-c" :class="{ on: F.mode === m }" :disabled="!!F.actors.length" @click="F.mode = m">{{ t(`make.modeK.${m}`) }}</button></div>
            </template>
            <span class="mk-gl">{{ t('make.aspect') }}</span>
            <div v-if="F.kind === 'beat'" class="mk-mu">{{ t('make.aspectBeat') }}</div>
            <div v-else class="chips">
              <button v-for="a in ['16:9', '9:16', '1:1']" :key="a" type="button" class="chip mk-c" :class="{ on: F.aspect === a }" @click="F.aspect = a">
                <Icon :name="a === '16:9' ? 'wide' : a === '9:16' ? 'tall' : 'square'" :size="14" />{{ a }}</button>
            </div>
            <template v-if="F.kind === 'beat'">
              <span class="mk-gl">{{ t('make.genre') }}</span>
              <div class="chips"><button v-for="g in GENRES" :key="g" type="button" class="chip mk-c" :class="{ on: F.genre === g }" @click="F.genre = g">{{ t(`beat.genre.${g}`) }}</button></div>
            </template>
          </div>

          <div class="mk-more" :class="{ open: moreOpen }">
            <button type="button" class="mk-more-h" :aria-expanded="moreOpen" aria-controls="mk-more-b" @click="toggleMore">
              <Icon name="sliders" :size="16" /><b>{{ t('make.more') }}</b>
              <span class="mk-mu">{{ F.kind === 'beat' ? t('make.moreSubBeat') : t('make.moreSub') }}</span>
              <Icon name="down" :size="16" cls="mk-chev" />
            </button>
            <div v-show="moreOpen" id="mk-more-b" class="mk-more-b">
              <div class="mk-stack">
                <span class="mk-gl">{{ t('make.quality') }}</span>
                <div class="chips"><button v-for="x in ['draft', 'final']" :key="x" type="button" class="chip mk-c" :class="{ on: F.quality === x }" @click="F.quality = x">{{ t(`make.qK.${x}`) }}</button></div>
              </div>
              <div class="mk-stack">
                <span class="mk-gl">{{ t('make.model') }}</span>
                <ModelPick v-model="F.video" compact :seconds="F.seconds" />
              </div>
              <div class="mk-stack">
                <span class="mk-gl">{{ t('make.lora') }}</span>
                <LoraSet :video="F.video" :loras="F.loras" :pics="F.pics" :pics-only="F.kind === 'beat'" @update:loras="F.loras = $event" @update:pics="F.pics = $event" />
              </div>
              <div v-if="F.kind === 'story' || F.kind === 'film'" class="mk-stack">
                <label class="mk-gl" for="mk-music">{{ t('make.music') }}</label><input id="mk-music" v-model="F.music" class="mk-in" :placeholder="t('make.musicPh')">
              </div>
              <div v-if="F.kind !== 'beat'" class="mk-stack">
                <label class="mk-gl" for="mk-name">{{ t('make.name') }}</label><input id="mk-name" v-model="F.name" class="mk-in" :placeholder="t('make.namePh')">
              </div>
            </div>
          </div>
        </section>
      </div>

      <!-- «Что получится»: the graph drawn small, the settings, the GPU time, the buttons -->
      <aside class="mk-side" :aria-label="t('make.outH')">
        <div class="mk-card">
          <div class="mk-out-h">
            <span class="mk-kic on"><Icon :name="KIND_ICON[F.kind as Kind]" :size="18" /></span>
            <div><small>{{ t('make.outH') }}</small><b>{{ F.kind === 'template' && tplOf ? tplOf.name : t(`make.kind.${F.kind}`) }}</b></div>
          </div>

          <ol v-if="scheme.length" class="mk-scheme" :aria-label="t('make.schemeLbl')">
            <li v-for="(col, i) in scheme" :key="i" class="mk-layer">
              <span v-for="c in col" :key="c.type" class="mk-node" :class="{ later: c.later }" :style="{ '--c': cellColor(c) }">{{ cellLabel(c) }}</span>
            </li>
          </ol>
          <p v-else class="mk-mu mk-empty">{{ F.kind === 'template' ? t('make.tplEmpty') : t('make.tplLoading') }}</p>
          <p v-if="hasLater" class="mk-mu mk-legend"><span class="mk-dash" aria-hidden="true" />{{ t('make.outLater') }}</p>

          <dl class="mk-sum">
            <template v-for="r in summary" :key="r.k"><dt>{{ r.k }}</dt><dd>{{ r.v }}</dd></template>
            <template v-if="estimate"><dt :title="gpuTitle">{{ t('make.gpu') }}</dt><dd :title="gpuTitle" class="mk-time"><Icon name="clock" :size="14" />{{ estimate }}</dd></template>
          </dl>

          <div class="mk-next">
            <template v-if="writes">
              <small>{{ t('make.stepsH') }}</small>
              <ol class="mk-steps"><li v-for="(s, i) in [t('make.step1'), t('make.step2'), t('make.step3')]" :key="i"><span>{{ i + 1 }}</span>{{ s }}</li></ol>
              <p class="mk-mu">{{ t('make.shootWriter') }}</p>
            </template>
            <p v-else class="mk-mu">{{ t('make.nextShoot') }}</p>
          </div>
          <div v-if="helpOpen === 'buttons'" class="mk-help"><p>{{ helpOf('buttons').intro }}</p><ul><li v-for="x in helpOf('buttons').list" :key="x">{{ x }}</li></ul></div>
        </div>

        <div class="mk-act">
          <p v-if="err" class="mk-err" role="alert">{{ err }}</p>
          <div class="mk-btns">
            <button type="button" class="primary" :disabled="!!busy || !!uploading" @click="go(false)"><Icon name="nodes" :size="16" />{{ busy === 'build' ? t('make.building') : t('make.build') }}</button>
            <button type="button" class="mk-shoot" :disabled="!!busy || !!uploading" @click="go(true)"><Icon name="clapper" :size="16" />{{ busy === 'shoot' ? t('make.building') : t('make.shoot') }}</button>
            <button type="button" class="q" :aria-expanded="helpOpen === 'buttons'" :title="t('make.helpQ')" @click="helpOpen = helpOpen === 'buttons' ? '' : 'buttons'">?</button>
          </div>
        </div>
      </aside>
    </div>
  </div>
</template>

<style scoped>
.mk { max-width: 1280px; margin: 0 auto; padding: 28px 32px 80px; }
.mk-head { max-width: 760px; margin-bottom: 22px; }
.mk-head h1 { display: flex; align-items: center; gap: 10px; margin: 0 0 6px; font-size: 26px; letter-spacing: -.01em; }
.mk-head .exp-tag { font-style: normal; font-size: 11px; font-weight: 600; text-transform: uppercase;
  padding: 2px 8px; border-radius: 6px; color: #ffcf7a; background: rgba(255, 180, 60, .14); border: 1px solid rgba(255, 180, 60, .35); }
.mk-head p { margin: 0; color: var(--soft); line-height: 1.5; }

.mk-layout { display: grid; grid-template-columns: minmax(0, 1fr) 360px; gap: 40px; align-items: start; }
.mk-main { display: flex; flex-direction: column; gap: 14px; min-width: 0; }

/* a section: a numbered step of the form */
.mk-sec { display: flex; flex-direction: column; gap: 10px; padding: 20px 22px 22px; border: 1px solid var(--rule); border-radius: 14px; background: var(--deep); }
.mk-sh { display: flex; align-items: center; gap: 10px; margin-bottom: 4px; }
.mk-sh h2 { margin: 0; font-size: 17px; font-weight: 600; }
.mk-n { display: grid; place-items: center; flex: none; width: 26px; height: 26px; border-radius: 50%; border: 1px solid var(--route-rule);
  background: var(--accent-bg); color: var(--accent-hi); font-size: 13px; font-weight: 600; font-variant-numeric: tabular-nums; }
.mk-lbl { display: flex; align-items: center; gap: 6px; font-weight: 600; font-size: 14px; color: var(--text); }
.mk-lbl svg { color: var(--accent-hi); }
.mk-sub { margin-top: 6px; }
.mk-mu { color: var(--muted); font-size: 12.5px; margin: 0; line-height: 1.45; }
.mk-note, .mk-err { margin: 0; font-size: 13px; color: var(--warn, #f59e0b); }
.mk-err { color: var(--bad, #ef4444); }
.mk-in { width: 100%; padding: 9px 11px; border-radius: 9px; border: 1px solid var(--rule-input); background: var(--field); color: inherit; font: inherit; }
.mk-in:focus-visible { outline: 2px solid var(--accent); outline-offset: 1px; border-color: transparent; }
.mk-big { padding: 13px 15px; font-size: 16px; line-height: 1.5; border-radius: 11px; }
textarea.mk-big { min-height: 132px; resize: vertical; }
.mk-narrow { width: auto; flex: none; }
.mk-num { width: 72px; padding: 6px 8px; border-radius: 8px; border: 1px solid var(--rule-input); background: var(--field); color: inherit; }
.mk-row { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.mk-row > .mk-in { flex: 1; min-width: 200px; }
.mk-row > .mk-narrow { flex: none; width: auto; min-width: 0; }
.mk-two { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
.mk-two > div { display: flex; flex-direction: column; gap: 6px; }
.mk-song { display: flex; flex-direction: column; gap: 8px; padding: 12px 14px; margin-bottom: 4px; border-radius: 11px; background: var(--panel); border: 1px solid var(--rule); }
.mk-group { display: flex; flex-direction: column; gap: 8px; }
.mk-group + .mk-group { padding-top: 14px; border-top: 1px solid var(--rule); }
.chip.mk-c { min-height: 32px; padding: 0 12px; font-size: 13.5px; }

/* 1 · the kind cards */
.mk-kinds { display: grid; grid-template-columns: repeat(3, 1fr); gap: 10px; }
.mk-kind { display: flex; align-items: flex-start; gap: 12px; padding: 14px; border-radius: 12px; border: 1px solid var(--rule-2); background: var(--panel);
  color: var(--soft); text-align: left; cursor: pointer; transition: border-color .15s, background-color .15s; }
.mk-kind:hover { border-color: var(--rule-3); background: var(--hover); }
.mk-kind:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
.mk-kic { display: grid; place-items: center; flex: none; width: 38px; height: 38px; border-radius: 10px; background: var(--field); color: var(--accent-hi); border: 1px solid var(--rule-2); }
.mk-kt { display: flex; flex-direction: column; gap: 3px; min-width: 0; }
.mk-kt b { font-size: 15px; color: var(--text); }
.mk-kt small { color: var(--muted); font-size: 12.5px; line-height: 1.35; }
.mk-kind.on { border-color: var(--accent); background: var(--route-on); box-shadow: inset 0 0 0 1px var(--accent); }
.mk-kind.on .mk-kt small { color: var(--soft); }
.mk-kic.on, .mk-kind.on .mk-kic { background: var(--grad); color: #fff; border-color: transparent; }

.mk-help { padding: 10px 14px; border-radius: 10px; background: var(--accent-bg); border: 1px solid var(--accent-deep); font-size: 13px; line-height: 1.45; }
.mk-help p { margin: 0 0 4px; }
.mk-help ul { margin: 0; padding-left: 18px; }
.mk-thumb { width: 56px; height: 56px; object-fit: cover; border-radius: 8px; }
.mk-face { width: 22px; height: 22px; border-radius: 50%; object-fit: cover; }
.mk-x { border: 0; background: none; color: inherit; cursor: pointer; padding: 0 0 0 4px; }
.mk-pop { max-width: 440px; padding: 8px; border-radius: 10px; border: 1px solid var(--rule-input); background: var(--panel); display: flex; flex-direction: column; gap: 6px; }
.mk-pop :deep(.hv-libl) { max-height: 260px; overflow: auto; }
.mk-hero { display: flex; flex-direction: column; gap: 6px; }
.mk-field { display: flex; flex-direction: column; gap: 6px; padding-top: 8px; }

/* 4 · how it looks */
.mk-grid { display: grid; grid-template-columns: 110px minmax(0, 1fr); gap: 12px 16px; align-items: center; }
.mk-gl { color: var(--muted); font-size: 13px; }
.mk-grid > * { min-width: 0; }
.mk-more { margin-top: 6px; border-top: 1px solid var(--rule); padding-top: 4px; }
.mk-more-h { display: flex; align-items: center; gap: 8px; width: 100%; padding: 10px 2px; border: 0; background: none; color: var(--soft); text-align: left; cursor: pointer; font: inherit; }
.mk-more-h b { font-size: 14px; color: var(--text); font-weight: 600; }
.mk-more-h .mk-mu { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.mk-more-h:hover b { color: #fff; }
.mk-more-h:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; border-radius: 6px; }
.mk-more-h :deep(.mk-chev) { color: var(--muted); transition: transform .15s; }
.mk-more.open .mk-more-h :deep(.mk-chev) { transform: rotate(180deg); }
.mk-more-b { display: flex; flex-direction: column; gap: 16px; padding: 6px 0 2px; }
.mk-stack { display: flex; flex-direction: column; gap: 8px; }

/* the side panel */
.mk-side { position: sticky; top: 20px; display: flex; flex-direction: column; gap: 12px; }
.mk-card { display: flex; flex-direction: column; gap: 14px; padding: 18px; border: 1px solid var(--rule-2); border-radius: 14px; background: var(--panel); }
.mk-out-h { display: flex; align-items: center; gap: 12px; }
.mk-out-h > div { display: flex; flex-direction: column; min-width: 0; }
.mk-out-h small { color: var(--muted); font-size: 12px; }
.mk-out-h b { font-size: 16px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.mk-scheme { list-style: none; margin: 0; padding: 12px; display: flex; flex-direction: column; gap: 16px; border-radius: 10px; background: var(--deep); border: 1px solid var(--rule); }
.mk-layer { position: relative; display: flex; flex-wrap: wrap; gap: 6px; }
.mk-layer + .mk-layer::before { content: ''; position: absolute; left: 18px; top: -15px; width: 1px; height: 13px; background: var(--rule-3); }
.mk-node { display: inline-flex; align-items: center; min-height: 28px; padding: 3px 10px 3px 11px; border: 1px solid var(--rule-2); border-radius: 7px;
  background: var(--field); box-shadow: inset 3px 0 0 var(--c); font-size: 12.5px; font-weight: 500; color: var(--text); }
.mk-node.later { border-style: dashed; border-color: var(--rule-3); background: transparent; box-shadow: none; color: var(--muted); }
.mk-legend { display: flex; align-items: center; gap: 8px; margin-top: -6px; }
.mk-dash { flex: none; width: 18px; height: 0; border-top: 1px dashed var(--rule-3); }
.mk-empty { padding: 14px; border: 1px dashed var(--rule-2); border-radius: 10px; text-align: center; }
.mk-sum { display: grid; grid-template-columns: auto minmax(0, 1fr); gap: 6px 14px; margin: 0; font-size: 13px; }
.mk-sum dt { color: var(--muted); }
.mk-sum dd { margin: 0; color: var(--text); overflow-wrap: anywhere; }
.mk-time { display: inline-flex; align-items: center; gap: 5px; color: var(--accent-hi) !important; font-weight: 600; }
.mk-next { display: flex; flex-direction: column; gap: 8px; padding-top: 12px; border-top: 1px solid var(--rule); }
.mk-next small { color: var(--muted); font-size: 12px; }
.mk-steps { list-style: none; margin: 0; padding: 0; display: flex; flex-wrap: wrap; gap: 6px; }
.mk-steps li { display: inline-flex; align-items: center; gap: 6px; padding: 4px 10px 4px 4px; border-radius: 14px; background: var(--field); font-size: 12.5px; color: var(--soft); }
.mk-steps span { display: grid; place-items: center; width: 18px; height: 18px; border-radius: 50%; background: var(--accent-deep); color: var(--accent-hi); font-size: 11px; font-weight: 600; }
.mk-act { display: flex; flex-direction: column; gap: 8px; }
.mk-btns { display: grid; grid-template-columns: 1fr auto; gap: 8px; align-items: center; }
.mk-btns .primary { grid-column: 1 / -1; min-height: 46px; width: 100%; justify-content: center; font-size: 15px; }
.mk-shoot { display: inline-flex; align-items: center; justify-content: center; gap: 8px; min-height: 40px; border-radius: 10px; border: 1px solid var(--route-rule);
  background: var(--accent-bg); color: var(--text); font: inherit; font-size: 14px; font-weight: 500; cursor: pointer; }
.mk-shoot:hover:not(:disabled) { border-color: var(--accent); color: #fff; }
.mk-shoot:disabled { opacity: .5; cursor: default; }
.mk-shoot svg { color: var(--accent-hi); }
.mk-shoot:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }

@media (max-width: 1100px) { .mk-layout { grid-template-columns: minmax(0, 1fr) 310px; gap: 24px; } .mk-kinds { grid-template-columns: 1fr 1fr; } }
/* a phone / a narrow window: one column, the panel after the form, the buttons a bar at the bottom */
@media (max-width: 860px) {
  .mk { padding: 18px 14px 150px; }
  .mk-layout { grid-template-columns: minmax(0, 1fr); }
  .mk-side { position: static; }
  .mk-sec { padding: 16px 14px 18px; }
  .mk-two, .mk-grid { grid-template-columns: minmax(0, 1fr); }
  .mk-grid :deep(.lpk-btn) { flex-wrap: wrap; row-gap: 4px; height: auto; min-height: 40px; padding-top: 6px; padding-bottom: 6px; max-width: 100%; text-align: left; }
  .mk-grid :deep(.lpk-sep) { display: none; }
  .mk-grid { gap: 6px; }
  .mk-grid > .mk-gl:not(:first-child) { margin-top: 8px; }
  .mk-act { position: fixed; left: 0; right: 0; bottom: 0; z-index: 30; padding: 10px 14px calc(10px + env(safe-area-inset-bottom)); background: var(--panel); border-top: 1px solid var(--rule-2); box-shadow: 0 -8px 24px rgba(0, 0, 0, .35); }
  .mk-btns { grid-template-columns: 1fr auto auto; }
  .mk-btns .primary { grid-column: auto; min-height: 44px; }
  .mk-shoot { min-height: 44px; padding: 0 14px; }
}
@media (max-width: 520px) {
  .mk-kinds { gap: 8px; }
  .mk-kind { flex-direction: column; gap: 8px; padding: 12px; }
  .mk-kic { width: 32px; height: 32px; }
  .mk-row > .mk-in { min-width: 0; }
}
@media (prefers-reduced-motion: reduce) { .mk-kind, .mk-more-h :deep(.mk-chev) { transition: none; } }
</style>
