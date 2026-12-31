<script setup lang="ts">
// The actor's form (new, or one's own: #/library/actors/new, #/library/actors/<id>/edit), one screen:
// the photo on the left (a drop zone, or the photo with its face box and check; «Нарисовать по
// описанию» with the picture model and its LoRA; «взять героя из ролика»), on the right the name, the kind, the look, the
// outfit and the voice (Russian first, the English for the model under a folded line), the turnaround sheet (a job, ~40 s,
// its LoRA), the tries in other looks and the character LoRA folded; the strip at the bottom says what saving needs.
// The actor is created on the server the first time something needs an id (a photo, a drawing, a sheet). The writer
// («Описать по фото», the translation) runs only on its own button. An old ?step=N goes to the part it was (?open=).
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { onBeforeRouteLeave, onBeforeRouteUpdate, useRoute, useRouter } from 'vue-router'
import Icon from '../components/Icon.vue'
import ZoomPic from '../components/library/ZoomPic.vue'
import TriesGrid from '../components/library/TriesGrid.vue'
import CropBox, { type Box } from '../components/library/CropBox.vue'
import ActorLoras from '../components/library/ActorLoras.vue'
import ActorPicLoras from '../components/library/ActorPicLoras.vue'
import WriterThinking from '../components/WriterThinking.vue'
import { api, post } from '../lib/api'
import { banner } from '../lib/store'
import { AUTO, L, loadLooks, previewUrl, tileStyle, GLYPH } from '../lib/looks'
import type { Job } from '../lib/types'
import { PIC_NAMES, textModel } from '../lib/drawers'
import {
  KINDS, baseName, openActorPic, createActor, getActor, hasPhoto, hasSheet, isImage, isMissing, listCandidates, uploadPhoto, waitJob,
  type Actor, type Candidate, type Check, type PicLoras,
} from '../lib/library'

const props = defineProps<{ aid: string }>()
const { t } = useI18n()
const route = useRoute()
const router = useRouter()

type Fields = { name: string; kind: string; look: string; look_ru: string; look_en: string; outfit_ru: string; outfit_en: string; voice_en: string; voice_ru: string; pic_loras: PicLoras }
const blank = (): Fields => ({ name: '', kind: 'person', look: '', look_ru: '', look_en: '', outfit_ru: '', outfit_en: '', voice_en: '', voice_ru: '', pic_loras: {} })
const id = ref('')   // the server's id; empty until the first thing that needs one
const actor = ref<Actor | null>(null)   // the server's copy: pictures, tries
const form = reactive<Fields>(blank())
const loaded = ref(false)
const dirty = ref(false)
// the form as last loaded or saved: dirty only when it differs (filling the form on load is not an edit)
const saved = ref('')
function markClean() { saved.value = JSON.stringify(form); dirty.value = false }
const bust = ref(0)   // a photo or sheet drawn again must not come from the browser's cache
const existing = ref(false)   // the actor was in the library when the form opened
const createdHere = ref(false)   // this form made the actor on the server (a photo, a drawing) ...
const savedOnce = ref(false)   // ... and «Сохранить» was not pressed yet: leaving takes the half-made actor away
let leaving = false
let alive = true
onBeforeUnmount(() => { alive = false })

// ---- loading ----
const openEn = reactive({ look: false, outfit: false, voice: false })   // the English line is open from the start when it is all the actor has
function fill(a: Actor) {
  id.value = a.id; actor.value = a
  Object.assign(form, { name: a.name || '', kind: a.kind || 'person', look: a.look || '', look_ru: a.look_ru || '', look_en: a.look_en || '',
    outfit_ru: a.outfit_ru || '', outfit_en: a.outfit_en || '', voice_en: a.voice_en || '', voice_ru: a.voice_ru || '',
    pic_loras: JSON.parse(JSON.stringify(a.pic_loras || {})) })
  openEn.look = !form.look_ru.trim() && !!form.look_en.trim()
  openEn.outfit = !form.outfit_ru.trim() && !!form.outfit_en.trim()
  openEn.voice = !form.voice_ru.trim() && !!form.voice_en.trim()
}
async function load() {
  loaded.value = false
  if (props.aid && props.aid !== 'new' && props.aid !== id.value) {
    try {
      const a = await getActor(props.aid)
      if (!a) { banner(t('library.loadFailed', { msg: props.aid })); router.replace('/library/actors'); return }
      fill(a); existing.value = true
    } catch (e) { banner(t('library.loadFailed', { msg: (e as Error).message })); router.replace('/library/actors'); return }
  }
  loaded.value = true
  markClean()
  await nextTick()
  openPart()
}
onMounted(() => { load(); loadLooks().catch(() => {}); loadModels() })
// the part ?open= (or the old ?step=) points at
const triesEl = ref<HTMLDetailsElement | null>(null)
const loraEl = ref<HTMLDetailsElement | null>(null)
const sheetEl = ref<HTMLElement | null>(null)
function openPart() {
  const o = String(route.query.open || ({ '3': 'sheet', '4': 'tries' } as Record<string, string>)[String(route.query.step || '')] || '')
  const el = o === 'tries' ? triesEl.value : o === 'lora' ? loraEl.value : o === 'sheet' ? sheetEl.value : null
  if (!el) return
  if (el instanceof HTMLDetailsElement) el.open = true
  el.scrollIntoView({ block: 'center' })
}
// The route changed under the open form: «new» is a clean form, another id is loaded; the id this form just created for
// itself (ensureId) keeps its state.
function resetNew() {
  id.value = ''; actor.value = null
  Object.assign(form, blank())
  Object.assign(openEn, { look: false, outfit: false, voice: false })
  check.value = null; checkMissing.value = false; cropped.value = false
  box.value = { x: 0.15, y: 0.05, w: 0.7, h: 0.7 }
  chosen.value = []; work.value = null; workErr.value = ''; descJob.value = null; descMsg.value = ''; nameErr.value = ''; trErr.value = ''
  drawOpen.value = false; heroOpen.value = false; existing.value = false; createdHere.value = false; savedOnce.value = false
  bust.value++; loaded.value = true; markClean()
}
watch(() => props.aid, (n) => {
  if (n === id.value) return
  if (n === 'new') resetNew()
  else { resetNew(); load() }
})
// leaving with something unsaved (or a half-made actor) asks; a «yes» takes a half-made actor away
const needsAsk = () => !leaving && (dirty.value || (createdHere.value && !savedOnce.value))
async function discardGhost() {
  if (!(createdHere.value && !savedOnce.value && id.value)) return
  const gone = id.value
  createdHere.value = false
  try { await api(`/api/actors/${gone}`, { method: 'DELETE' }) } catch { /* a drawing job still runs: the actor stays, nameless, in the library */ }
}
onBeforeRouteUpdate((to) => (to.params.aid === id.value || !needsAsk() ? true : confirm(t('library.leaveAsk'))))
watch(form, () => { dirty.value = loaded.value && JSON.stringify(form) !== saved.value }, { deep: true })
onBeforeRouteLeave(() => {
  if (!needsAsk()) return true
  if (!confirm(t('library.leaveAsk'))) return false
  discardGhost()
  return true
})
function cancel() {
  if (needsAsk() && !confirm(t('library.leaveAsk'))) return
  discardGhost()
  leaving = true
  router.push(existing.value && id.value ? `/library/actors/${id.value}` : '/library/actors')
}

const refresh = async () => { if (id.value) { const a = await getActor(id.value); if (a) { actor.value = a; bust.value++ } } }
const url = (which: 'face' | 'photo' | 'turn') => (actor.value?.images?.[which] ? `/api/actors/${id.value}/image/${which}?v=${actor.value.images[which]}&b=${bust.value}` : '')
const zoomIt = (k: Parameters<typeof openActorPic>[1]) => { if (actor.value) openActorPic({ ...actor.value, name: form.name.trim() || actor.value.name }, k, bust.value) }
const photo = computed(() => url('photo'))
const noPhoto = computed(() => !(actor.value && hasPhoto(actor.value)))
const hasLook = computed(() => !!(form.look_ru.trim() || form.look_en.trim()))

// ---- the id, saving ----
// the form moves its own address (…/new -> …/<id>/edit) once the actor exists: not a «leave», nothing to ask
const moveTo = (path: string) => { leaving = true; return router.replace({ path }).finally(() => { leaving = false }) }
let creating: Promise<string> | null = null
function ensureId(): Promise<string> {
  if (id.value) return Promise.resolve(id.value)
  creating ||= createActor(form.name.trim() || t('library.untitled'), body())
    .then((a) => { id.value = a.id; actor.value = a; createdHere.value = true; moveTo(`/library/actors/${a.id}/edit`); return a.id })
    .finally(() => { creating = null })
  return creating
}
// the LoRA picks as the server keeps them: only the models that have some (an empty object clears them)
const picLoras = () => Object.fromEntries((['krea', 'moss', 'flux2'] as const).filter((m) => form.pic_loras[m]?.length).map((m) => [m, form.pic_loras[m]]))
const body = () => ({ ...form, name: form.name.trim() || actor.value?.name || t('library.untitled'), pic_loras: picLoras() })
const saving = ref(false)
const nameErr = ref('')
async function persist(): Promise<void> {   // the form to the server, no word about it
  const aid = await ensureId()
  actor.value = await put(aid)
  markClean()
}
const put = async (aid: string) => {
  const a = await api<Actor>(`/api/actors/${aid}`, { method: 'PUT', body: body() })
  return { ...actor.value, ...a } as Actor
}
// what saving needs: a face (the photo) and a name; an actor that was in the library before this form keeps being savable
const hasFace = computed(() => !noPhoto.value || !!actor.value?.images?.face)
const canSave = computed(() => !!form.name.trim() && (hasFace.value || existing.value))
const need = computed(() => (!form.name.trim() && !hasFace.value ? t('actorform.needBoth') : !hasFace.value ? t('actorform.needPhoto') : t('actorform.needName')))
const readyList = computed(() => [t('actorform.rFace'), actor.value && hasSheet(actor.value) ? t('actorform.rSheet') : '', form.voice_ru.trim() || form.voice_en.trim() ? t('actorform.rVoice') : ''].filter(Boolean).join(', '))
async function save() {
  if (!form.name.trim()) { nameErr.value = t('library.needName'); nameEl.value?.focus(); return }
  if (!canSave.value) return
  nameErr.value = ''
  saving.value = true
  try {
    await persist(); await refresh()
    savedOnce.value = true; createdHere.value = false; leaving = true
    banner(t('library.saved', { name: form.name }), 'info')
    router.push(`/library/actors/${id.value}`)
  } catch (e) { leaving = false; banner((e as Error).message) } finally { saving.value = false }
}

// ---- the face: a photo, a drawing from words, a hero of a video ----
const nameEl = ref<HTMLInputElement | null>(null)
const fileEl = ref<HTMLInputElement | null>(null)
const over = ref(false)
const upBusy = ref(false)
const check = ref<Check | null>(null)
const checkMissing = ref(false)
const box = ref<Box>({ x: 0.15, y: 0.05, w: 0.7, h: 0.7 })
const cropBusy = ref(false)
const cropped = ref(false)

async function loadCheck() {
  check.value = null; checkMissing.value = false
  if (!id.value || noPhoto.value) return
  try { check.value = await api<Check>(`/api/actors/${id.value}/check`) } catch (e) { checkMissing.value = isMissing(e) }
}
watch([id, noPhoto], () => { if (!check.value) loadCheck() })
async function takeFile(f: File | undefined) {
  if (!f) return
  if (!isImage(f)) { banner(t('library.photoHint')); return }
  upBusy.value = true; cropped.value = false
  try {
    if (!id.value && !form.name.trim()) form.name = baseName(f)
    const aid = await ensureId()
    const r = await uploadPhoto(aid, f)
    actor.value = { ...actor.value, ...r } as Actor
    bust.value++
    box.value = { x: 0.15, y: 0.05, w: 0.7, h: 0.7 }
    drawOpen.value = false; heroOpen.value = false
    if (r.check) { check.value = r.check; checkMissing.value = false } else await loadCheck()
    await refresh()
  } catch (e) { banner((e as Error).message) } finally { upBusy.value = false }
}
function pickFile(ev: Event) {
  const el = ev.target as HTMLInputElement
  const f = el.files?.[0]; el.value = ''
  takeFile(f)
}
function dropFile(ev: DragEvent) { over.value = false; takeFile([...(ev.dataTransfer?.files || [])].find(isImage)) }
async function doCrop() {
  if (!id.value) return
  cropBusy.value = true
  try {
    const b = box.value
    actor.value = { ...actor.value, ...(await post<Actor>(`/api/actors/${id.value}/crop`, { box: [b.x, b.y, b.w, b.h] })) } as Actor
    bust.value++; cropped.value = true
    box.value = { x: 0.1, y: 0.1, w: 0.8, h: 0.8 }
    await loadCheck(); await refresh()
  } catch (e) { banner((e as Error).message) } finally { cropBusy.value = false }
}
const setKind = (k: string) => { form.kind = k }

// the photo drawn from the look: the model (only the ready ones) and its LoRA, a job of ~20 s
const drawOpen = ref(false)
const models = ref<Record<string, string | null> | null>(null)   // draw-models: model -> null (ready) | why not
type PhotoModel = 'krea' | 'moss' | 'flux2' | 'flux3'
const photoModel = (): PhotoModel => { const m = textModel(); return m === 'krea2' ? 'krea' : m }   // «Настройки» draw from words with it
const drawModel = ref<PhotoModel>(photoModel())
const MODELS = ([['krea', PIC_NAMES.krea2], ['moss', PIC_NAMES.moss], ['flux2', PIC_NAMES.flux2], ['flux3', PIC_NAMES.flux3]] as [PhotoModel, string][]).map(([id, name]) => ({ id, name }))
const canDraw = computed(() => MODELS.filter((m) => models.value && models.value[m.id] === null))
async function loadModels() {
  try { models.value = await api<Record<string, string | null>>('/api/actors/draw-models') } catch { models.value = {} }
  if (!canDraw.value.some((m) => m.id === drawModel.value) && canDraw.value.length) drawModel.value = canDraw.value[0].id
}
const whyNot = computed(() => (models.value ? Object.values(models.value).filter(Boolean).join(' ') : ''))
const setPicLoras = (m: 'krea' | 'moss' | 'flux2', list: NonNullable<PicLoras['krea']>) => { form.pic_loras = { ...form.pic_loras, [m]: list } }
async function drawPhoto() {
  if (work.value || !canDraw.value.some((m) => m.id === drawModel.value)) return
  workErr.value = ''
  if (!hasLook.value) { setErr('photo', t('actorform.needLookPhoto')); return }
  try {
    await englishLook('photo')
    if (!form.look_en.trim()) return
    await persist()   // the look and the LoRA picks are on the server before it draws
    const ok = await runJob('photo', await post<Job>(`/api/actors/${id.value}/draw-photo`, { model: drawModel.value }), t('actorform.drawingPhoto'), 20)
    if (ok) { box.value = { x: 0.15, y: 0.05, w: 0.7, h: 0.7 }; cropped.value = false; drawOpen.value = false; await loadCheck() }
  } catch (e) { work.value = null; setErr('photo', (e as Error).message) }
}

// heroes of past videos
const heroOpen = ref(false)
const cands = ref<Candidate[] | null>(null)
const candErr = ref('')
const taking = ref('')
async function loadCands() {
  if (cands.value) return
  try { cands.value = await listCandidates() } catch (e) { cands.value = []; candErr.value = isMissing(e) ? t('library.unavailable') : t('library.loadFailed', { msg: (e as Error).message }) }
}
watch(heroOpen, (s) => { if (s) loadCands() })
const candKey = (c: Candidate) => `${c.project}:${c.node ?? ''}:${c.cast ?? ''}`
async function takeHero(c: Candidate) {
  taking.value = candKey(c)
  try {
    const prev = createdHere.value && !savedOnce.value ? id.value : ''
    const a = await post<Actor>('/api/actors/from-hero', { project: c.project, node: c.node, cast: c.cast, name: c.name })
    const full = (await getActor(a.id)) || a
    fill(full); markClean(); bust.value++
    createdHere.value = true; savedOnce.value = false; heroOpen.value = false
    cands.value = (cands.value || []).filter((x) => candKey(x) !== candKey(c))
    moveTo(`/library/actors/${a.id}/edit`)
    loadCheck()
    if (prev && prev !== a.id) api(`/api/actors/${prev}`, { method: 'DELETE' }).catch(() => {})   // the one this form made before
  } catch (e) { banner((e as Error).message) } finally { taking.value = '' }
}

// ---- the look: the writer and the translation, each on its own button ----
const tr = ref('')   // which field is being translated
const trErr = ref('')
async function translate(field: 'look' | 'outfit' | 'voice', to: 'en' | 'ru') {
  const from = (form as any)[`${field}_${to === 'en' ? 'ru' : 'en'}`] as string
  if (!from.trim()) return
  tr.value = field + to; trErr.value = ''
  try {
    const r = await post<{ text: string }>('/api/actors/translate', { text: from, to, field, kind: form.kind })
    ;(form as any)[`${field}_${to}`] = r.text
  } catch (e) { trErr.value = isMissing(e) ? t('library.unavailable') : `${t('library.translateFail')}: ${(e as Error).message}` } finally { tr.value = '' }
}
// a drawing is made from the English look: whoever presses «Нарисовать» gets the Russian look translated first
async function englishLook(at: 'photo' | 'sheet') {
  if (form.look_en.trim() || !form.look_ru.trim()) return
  work.value = { what: t('library.translatingFirst'), secs: 0, queued: false, est: 10, at }
  await translate('look', 'en')
  work.value = null
  if (!form.look_en.trim()) setErr(at, trErr.value || t('library.translateFail'))
}
const descJob = ref<Job | null>(null)
const descMsg = ref('')
const describing = computed(() => !!descJob.value && ['queued', 'running'].includes(descJob.value.status))
async function describe() {
  if (noPhoto.value || describing.value) return
  descMsg.value = ''
  try {
    const aid = await ensureId()
    await persist()   // the photo and the texts the writer may be compared with are on the server
    const first = await post<Job>(`/api/actors/${aid}/describe`, {})
    const j = await waitJob(first, (x) => { descJob.value = x }, () => alive)
    if (!j) return
    if (j.status !== 'done') { descMsg.value = j.error || t('library.describeFail'); return }
    const r = j.result || {}
    const pick = (k: string, ...alt: string[]) => [r[k], ...alt.map((a) => r[a])].find((v) => typeof v === 'string' && v.trim())
    for (const k of ['look_en', 'look_ru', 'outfit_en', 'outfit_ru'] as const) {
      const v = pick(k, k === 'look_en' ? 'en' : k === 'look_ru' ? 'ru' : '')
      if (v) form[k] = v
    }
    descMsg.value = t('library.describeDone')
  } catch (e) { descMsg.value = isMissing(e) ? t('library.unavailable') : (e as Error).message } finally { descJob.value = null }
}

// ---- jobs: the photo, the sheet, the tries ----
type At = 'photo' | 'sheet' | 'tries'
interface Work { what: string; secs: number; queued: boolean; est: number; at: At }
const work = ref<Work | null>(null)
const workErr = ref('')
const errAt = ref<At>('sheet')
const setErr = (at: At, msg: string) => { errAt.value = at; workErr.value = msg }
const errFor = (at: At) => (errAt.value === at ? workErr.value : '')
const workFor = (at: At) => (work.value?.at === at ? work.value : null)
const sheetUrl = computed(() => url('turn'))
async function runJob(at: At, first: Job, what: string, est: number) {
  const j = await waitJob(first, (x) => { work.value = { what, secs: Math.round(x.elapsed || 0), queued: x.status === 'queued', est: x.estimate || est, at } }, () => alive)
  work.value = null
  if (!j) { if (alive) { setErr(at, t('library.pollLost')); await refresh() } return false }   // the picture may be there all the same
  if (j.status !== 'done') { setErr(at, j.error || t('library.failed')); return false }
  await refresh()
  return true
}
async function drawSheet() {
  if (work.value) return
  workErr.value = ''
  if (noPhoto.value && !hasLook.value) { setErr('sheet', t('library.needLook')); return }
  try {
    if (noPhoto.value) { await englishLook('sheet'); if (!form.look_en.trim()) return }   // no photo: the server draws one from the English look first
    await persist()
    await runJob('sheet', await post<Job>(`/api/actors/${id.value}/sheet`, {}), t('library.drawing'), 40)
  } catch (e) { work.value = null; setErr('sheet', (e as Error).message) }
}

// ---- the tries ----
const FIRST = ['anime', 'cartoon3d', 'clay', 'live_cinema']
const looks = computed(() => L.looks.filter((x) => x.id !== AUTO).sort((a, b) => (FIRST.indexOf(a.id) + 1 || 99) - (FIRST.indexOf(b.id) + 1 || 99)))
const chosen = ref<string[]>([])
const toggle = (k: string) => { chosen.value = chosen.value.includes(k) ? chosen.value.filter((x) => x !== k) : chosen.value.length < 4 ? [...chosen.value, k] : chosen.value }
const canTry = computed(() => !noPhoto.value || !!actor.value?.images?.face)
// what a try shows: the face, the full-length figure, or both (a pair); remembered in this browser
type Frame = 'face' | 'body' | 'both'
const FRAME_KEY = 'remiqora.tries.frame'
const frame = ref<Frame>((() => { try { const v = localStorage.getItem(FRAME_KEY); return v === 'face' || v === 'body' ? v : 'both' } catch { return 'both' } })())
watch(frame, (v) => { try { localStorage.setItem(FRAME_KEY, v) } catch { /* private window */ } })
const pics = computed(() => chosen.value.length * 2 * (frame.value === 'both' ? 2 : 1))
const secsFor = (n: number) => 12 * n + 10
async function shootTries() {
  if (work.value || !chosen.value.length) return
  workErr.value = ''
  try {
    await persist()
    await runJob('tries', await post<Job>(`/api/actors/${id.value}/tries`, { looks: chosen.value, seeds: 2, frame: frame.value }), t('library.trying'), secsFor(pics.value))
  } catch (e) { setErr('tries', (e as Error).message) }
}
async function pickTry(f: string) {
  const x = actor.value?.tries?.find((y) => y.file === f)
  if (work.value || !confirm(t(x && (x.frame === 'body' || x.pair) ? 'library.takeAskBody' : 'library.takeAsk'))) return
  workErr.value = ''
  try {
    const r = await post<{ actor: Actor; job: Job | null }>(`/api/actors/${id.value}/tries/${f}/pick`, { sheet: true })
    await refresh()
    if (r.job) await runJob('sheet', r.job, t('library.drawing'), 40)
  } catch (e) { setErr('tries', (e as Error).message) }
}
async function clearTries() {
  if (!confirm(t('library.clearAsk', { n: actor.value?.tries?.length || 0 }))) return
  try { await api(`/api/actors/${id.value}/tries`, { method: 'DELETE' }); await refresh() } catch (e) { setErr('tries', (e as Error).message) }
}
async function delTry(f: string) {
  try { await api(`/api/actors/${id.value}/tries/${f}`, { method: 'DELETE' }); await refresh() } catch (e) { setErr('tries', (e as Error).message) }
}
const pct = (w: Work) => (w.queued ? 3 : Math.min(95, (100 * w.secs) / Math.max(1, w.est)))
</script>

<template>
  <div>
    <div class="ae-crumb"><router-link to="/library/actors">{{ t('library.crumb') }}</router-link><span aria-hidden="true">›</span>
      <router-link v-if="existing && id" :to="`/library/actors/${id}`">{{ form.name.trim() || t('library.editorTitleNew') }}</router-link><b v-else>{{ t('library.editorTitleNew') }}</b></div>
    <div v-if="loaded" class="af">
      <div class="af-grid">
        <!-- the face -->
        <div class="af-portrait">
          <template v-if="!noPhoto">
            <div class="af-shot" :class="{ over }" @dragover.prevent="over = true" @dragleave="over = false" @drop.prevent="dropFile">
              <CropBox v-model="box" :src="photo" :alt="t('library.photoAlt')" :label="t('library.cropBox')" />
            </div>
            <p v-if="upBusy" class="lib-note">{{ t('library.uploading') }}</p>
            <ul v-if="check" class="ae-chk" :aria-label="t('library.checks')">
              <li style="list-style: none; color: var(--soft)"><b>{{ t('library.checkSize', { w: check.w, h: check.h }) }}</b></li>
              <li v-for="(n, i) in check.notes || []" :key="i" :class="{ warn: n.level === 'warn' }">{{ n.text }}</li>
            </ul>
            <p v-else-if="checkMissing" class="lib-note">{{ t('library.checkLater') }}</p>
            <p class="lib-note">{{ t('library.cropHint') }}</p>
            <div class="lib-chips">
              <button type="button" class="btn lib-btn-sm" :disabled="cropBusy || upBusy" @click="doCrop"><Icon name="crop" :size="14" />{{ t('library.crop') }}</button>
              <button type="button" class="btn lib-btn-sm" @click="zoomIt('photo')"><Icon name="search" :size="14" />{{ t('library.zoomPhoto') }}</button>
            </div>
            <p v-if="cropped" class="lib-note lib-ok">{{ t('library.cropped') }}. {{ t('library.originalKept') }}</p>
            <p class="af-src"><button type="button" class="af-link" :disabled="upBusy" @click="fileEl?.click()">{{ t('actorform.replacePhoto') }}</button>
              <template v-if="actor?.photo_drawn"> · <button type="button" class="af-link" @click="drawOpen = !drawOpen">{{ t('actorform.drawAnother') }}</button></template></p>
          </template>

          <template v-else-if="heroOpen">
            <div class="af-hero">
              <p class="lib-note">{{ t('library.heroIntro') }}</p>
              <p v-if="cands === null" class="lib-note">{{ t('common.loading') }}</p>
              <p v-else-if="candErr" class="lib-empty">{{ candErr }}</p>
              <p v-else-if="!cands.length" class="lib-empty">{{ t('library.heroNone') }}</p>
              <div v-else class="ae-from">
                <div v-for="c in cands" :key="candKey(c)">
                  <img v-if="c.image" :src="c.image" :alt="t('library.heroAlt', { name: c.name })" loading="lazy">
                  <span v-else class="ph" aria-hidden="true" />
                  <b>{{ c.name }}</b><small>{{ t('library.heroIn', { project: c.project_name }) }}</small>
                  <button type="button" class="btn lib-btn-sm" :disabled="!!taking" @click="takeHero(c)">{{ taking === candKey(c) ? t('library.taking') : t('library.take') }}</button>
                </div>
              </div>
            </div>
            <p class="af-src"><button type="button" class="af-link" @click="heroOpen = false">{{ t('actorform.backToPhoto') }}</button></p>
          </template>

          <template v-else-if="!drawOpen">
            <div class="af-drop" :class="{ over }" @dragover.prevent="over = true" @dragleave="over = false" @drop.prevent="dropFile">
              <div><b>{{ upBusy ? t('library.uploading') : t('actorform.photoTitle') }}</b>
                <template v-if="!upBusy">{{ t('library.dropPhoto') }} <button type="button" class="af-link" @click="fileEl?.click()">{{ t('library.chooseFile') }}</button><br>
                  <span class="lib-note">{{ t('actorform.photoSub') }}</span></template></div>
            </div>
            <p class="af-src">{{ t('actorform.noPhoto') }} <button type="button" class="af-link" @click="drawOpen = true">{{ t('actorform.drawFromWords') }}</button>
              {{ t('actorform.or') }} <button type="button" class="af-link" @click="heroOpen = true">{{ t('actorform.fromVideo') }}</button></p>
          </template>

          <!-- the photo drawn from the look: the model, its LoRA, the button -->
          <div v-if="drawOpen" class="af-gen">
            <h3>{{ t('actorform.genTitle') }}</h3>
            <p>{{ t('actorform.genSub') }}</p>
            <div v-if="canDraw.length" class="lib-seg" role="group" :aria-label="t('actorform.genWith')">
              <button v-for="m in canDraw" :key="m.id" type="button" :aria-pressed="drawModel === m.id" @click="drawModel = m.id">{{ m.name }}</button>
            </div>
            <p v-else-if="models" class="lib-err">{{ whyNot || t('actorform.noModels') }}</p>
            <p v-if="canDraw.length && drawModel === 'flux3'" class="lib-note">{{ t('actorform.noLoraFor', { model: PIC_NAMES.flux3 }) }}</p>
            <ActorPicLoras v-else-if="canDraw.length && drawModel !== 'flux3'" :model="drawModel" :picks="form.pic_loras" :disabled="!!work" @change="setPicLoras(drawModel, $event)" />
            <button type="button" class="af-draw" :disabled="!!work || !canDraw.length" @click="drawPhoto"><Icon name="brush" :size="15" />{{ t('actorform.drawPhoto') }}</button>
            <template v-if="workFor('photo')">
              <div class="ae-prog" role="progressbar" :aria-valuenow="Math.round(pct(workFor('photo')!))" aria-valuemin="0" aria-valuemax="100"><i :style="{ width: pct(workFor('photo')!) + '%' }" /></div>
              <p class="lib-note" role="status">{{ workFor('photo')!.queued ? t('library.queue') : t('library.working', { what: workFor('photo')!.what, s: workFor('photo')!.secs }) }}</p>
            </template>
            <p v-if="errFor('photo')" class="lib-err">{{ errFor('photo') }}</p>
            <p v-if="noPhoto" class="af-src">{{ t('actorform.havePhoto') }} <button type="button" class="af-link" @click="drawOpen = false">{{ t('actorform.uploadFile') }}</button></p>
          </div>
          <input ref="fileEl" type="file" accept="image/png,image/jpeg,image/webp" hidden @change="pickFile">
        </div>

        <!-- the words and the rest -->
        <div class="af-fields">
          <div class="af-name">
            <input ref="nameEl" v-model="form.name" class="af-nameline" :placeholder="t('actorform.namePh')" maxlength="200" :aria-label="t('actorform.nameLabel')" :aria-invalid="!!nameErr">
            <p v-if="nameErr" class="lib-err">{{ nameErr }}</p>
          </div>

          <div class="af-fld"><div class="af-lab" id="af-kind">{{ t('library.whoIs') }}</div>
            <div class="lib-seg" role="group" aria-labelledby="af-kind">
              <button v-for="k in KINDS" :key="k" type="button" :aria-pressed="form.kind === k" @click="setKind(k)">{{ t(`library.kindOne.${k}`) }}</button>
            </div></div>

          <div class="af-fld">
            <div class="af-lab"><label for="af-look">{{ t('actorform.look') }}</label><small>{{ t('actorform.lookNote') }}</small>
              <span class="af-r"><button type="button" class="af-ask" :disabled="noPhoto || describing" :title="noPhoto ? t('library.describeNeedPhoto') : ''" @click="describe"><Icon name="spark" :size="14" />{{ t('library.describe') }}</button></span></div>
            <textarea id="af-look" v-model="form.look_ru" class="field-in" rows="3" :placeholder="t('actorform.lookPh')" />
            <WriterThinking v-if="descJob" :job="descJob" compact />
            <p v-if="describing" class="lib-note">{{ t('library.describing') }}</p>
            <p v-else-if="descMsg" class="lib-note" role="status">{{ descMsg }}</p>
            <details class="af-en" :open="openEn.look" @toggle="openEn.look = ($event.target as HTMLDetailsElement).open">
              <summary>{{ t('actorform.enForModel') }}</summary>
              <textarea v-model="form.look_en" class="field-in en" rows="2" lang="en" :aria-label="t('library.lookEn')" />
              <div class="lib-chips">
                <button type="button" class="af-ask" :disabled="!!tr || !form.look_ru.trim()" @click="translate('look', 'en')">{{ tr === 'looken' ? t('library.translating') : t('actorform.retranslate') }}</button>
                <button v-if="!form.look_ru.trim() && form.look_en.trim()" type="button" class="af-ask" :disabled="!!tr" @click="translate('look', 'ru')">{{ t('actorform.toRu') }}</button>
              </div>
            </details>
          </div>

          <div class="af-two">
            <div class="af-fld">
              <div class="af-lab"><label for="af-outfit">{{ t('actorform.outfit') }}</label><small>{{ t('actorform.outfitNote') }}</small></div>
              <input id="af-outfit" v-model="form.outfit_ru" class="field-in" :placeholder="t('actorform.outfitPh')" maxlength="1000">
              <details class="af-en" :open="openEn.outfit" @toggle="openEn.outfit = ($event.target as HTMLDetailsElement).open">
                <summary>{{ t('actorform.enForModel') }}</summary>
                <input v-model="form.outfit_en" class="field-in en" lang="en" maxlength="1000" :aria-label="t('library.outfitEn')">
                <div class="lib-chips">
                  <button type="button" class="af-ask" :disabled="!!tr || !form.outfit_ru.trim()" @click="translate('outfit', 'en')">{{ tr === 'outfiten' ? t('library.translating') : t('actorform.retranslate') }}</button>
                  <button v-if="!form.outfit_ru.trim() && form.outfit_en.trim()" type="button" class="af-ask" :disabled="!!tr" @click="translate('outfit', 'ru')">{{ t('actorform.toRu') }}</button>
                </div>
              </details>
            </div>
            <div class="af-fld">
              <div class="af-lab"><label for="af-voice">{{ t('actorform.voice') }}</label><small>{{ t('actorform.voiceNote') }}</small></div>
              <input id="af-voice" v-model="form.voice_ru" class="field-in" :placeholder="t('actorform.voicePh')" maxlength="500">
              <details class="af-en" :open="openEn.voice" @toggle="openEn.voice = ($event.target as HTMLDetailsElement).open">
                <summary>{{ t('actorform.enForModel') }}</summary>
                <input v-model="form.voice_en" class="field-in en" lang="en" maxlength="500" :aria-label="t('library.voiceEn')">
                <div class="lib-chips">
                  <button type="button" class="af-ask" :disabled="!!tr || !form.voice_ru.trim()" @click="translate('voice', 'en')">{{ tr === 'voiceen' ? t('library.translating') : t('actorform.retranslate') }}</button>
                  <button v-if="!form.voice_ru.trim() && form.voice_en.trim()" type="button" class="af-ask" :disabled="!!tr" @click="translate('voice', 'ru')">{{ t('actorform.toRu') }}</button>
                </div>
              </details>
            </div>
          </div>
          <p v-if="trErr" class="lib-err">{{ trErr }}</p>
          <p class="lib-note">{{ t('library.describeNote') }}</p>

          <!-- the sheet -->
          <div ref="sheetEl" class="af-sheet">
            <div class="af-row">
              <div class="af-lab" style="margin: 0">{{ t('library.sheet') }}</div>
              <p>{{ t('actorform.sheetSub') }}</p>
              <button v-if="!sheetUrl" type="button" class="btn af-acc" :disabled="!!work" @click="drawSheet"><Icon name="brush" :size="15" />{{ t('actorform.drawSheet') }}</button>
              <button v-else type="button" class="btn" :disabled="!!work" @click="drawSheet"><Icon name="reset" :size="15" />{{ t('library.redraw') }}</button>
            </div>
            <p v-if="noPhoto" class="lib-note lib-warn">{{ t('library.drawKrea') }}</p>
            <template v-if="workFor('sheet')">
              <div class="ae-prog" role="progressbar" :aria-valuenow="Math.round(pct(workFor('sheet')!))" aria-valuemin="0" aria-valuemax="100"><i :style="{ width: pct(workFor('sheet')!) + '%' }" /></div>
              <p class="lib-note" role="status">{{ workFor('sheet')!.queued ? t('library.queue') : t('library.working', { what: workFor('sheet')!.what, s: workFor('sheet')!.secs }) }}</p>
            </template>
            <p v-if="errFor('sheet')" class="lib-err">{{ errFor('sheet') }}</p>
            <ZoomPic v-if="sheetUrl" class="af-sheetpic" :src="sheetUrl" :alt="t('library.sheetAlt', { name: form.name || t('library.untitled') })" @open="zoomIt('turn')" />
            <div v-else class="af-ghosts" aria-hidden="true"><i>{{ t('actorform.front') }}</i><i>{{ t('actorform.side') }}</i><i>{{ t('actorform.back') }}</i></div>
            <ActorPicLoras model="flux2" :picks="form.pic_loras" :label="t('actorform.loraSheet')" :disabled="!!work" @change="setPicLoras('flux2', $event)" />
            <p v-if="!sheetUrl" class="lib-note">{{ t('actorform.sheetAuto') }}</p>
          </div>

          <details ref="triesEl" class="af-more">
            <summary>{{ t('actorform.triesTitle') }}<small>{{ t('library.optional') }}</small></summary>
            <p class="lib-note">{{ t('library.triesIntro') }}</p>
            <p v-if="!canTry" class="lib-note lib-warn">{{ t('library.needSheetFirst') }}</p>
            <div class="af-fld"><span class="lbl" id="ae-frame">{{ t('library.frameLbl') }}</span>
              <div class="lib-seg" role="group" aria-labelledby="ae-frame">
                <button v-for="f in (['face', 'body', 'both'] as const)" :key="f" type="button" :aria-pressed="frame === f" @click="frame = f">{{ t(`library.frame.${f}`) }}</button>
              </div></div>
            <div class="ae-looks" role="group" :aria-label="t('actorform.triesTitle')">
              <button v-for="x in looks" :key="x.id" type="button" class="ae-lk" :aria-pressed="chosen.includes(x.id)" @click="toggle(x.id)">
                <span class="t" :style="x.preview ? { backgroundImage: `url(${previewUrl(x.id)})` } : tileStyle(x)"><template v-if="!x.preview">{{ GLYPH[x.group] || '' }}</template></span>
                <span class="n">{{ x.name }}</span>
              </button>
            </div>
            <div class="lib-chips">
              <button type="button" class="btn" :disabled="!!work || !chosen.length || !canTry" @click="shootTries"><Icon name="layers" />{{ t('library.makeTries', { n: pics }) }}</button>
              <span class="lib-note">{{ chosen.length ? t('library.triesTime', { s: secsFor(pics) }) : t('library.triesPick') }}</span>
              <button v-if="actor?.tries?.length" type="button" class="btn lib-btn-q" :disabled="!!work" @click="clearTries">{{ t('library.clearTries') }}</button>
            </div>
            <template v-if="workFor('tries')">
              <div class="ae-prog" role="progressbar" :aria-valuenow="Math.round(pct(workFor('tries')!))" aria-valuemin="0" aria-valuemax="100"><i :style="{ width: pct(workFor('tries')!) + '%' }" /></div>
              <p class="lib-note" role="status">{{ workFor('tries')!.queued ? t('library.queue') : t('library.working', { what: workFor('tries')!.what, s: workFor('tries')!.secs }) }}</p>
            </template>
            <p v-if="errFor('tries')" class="lib-err">{{ errFor('tries') }}</p>
            <TriesGrid v-if="actor?.tries?.length" :actor="actor" :bust="bust" :busy="!!work" @pick="pickTry" @del="delTry" @open="(f) => zoomIt(`try:${f}`)" />
            <p v-else class="lib-note">{{ t('library.triesNone') }}</p>
          </details>

          <details ref="loraEl" class="af-more">
            <summary>{{ t('lora.actor.title') }}<small>{{ actor?.loras?.length ? actor.loras.length : t('actorform.none') }}</small></summary>
            <ActorLoras v-if="actor" :actor="actor" @reload="refresh" />
            <p v-else class="lib-note">{{ t('actorform.loraAfterFace') }}</p>
          </details>
        </div>
      </div>

      <!-- what saving needs -->
      <div class="af-save">
        <p class="af-need" role="status"><template v-if="!canSave">{{ need }}</template><template v-else><b>{{ t('actorform.readyHead') }}</b> {{ readyList }}.<template v-if="!sheetUrl"> {{ t('actorform.sheetAutoShort') }}</template></template></p>
        <button type="button" class="btn" @click="cancel">{{ t('actorform.cancel') }}</button>
        <button type="button" class="af-sv" :disabled="!canSave || saving || !!work" @click="save">{{ saving ? t('library.saving') : t('library.save') }}</button>
      </div>
    </div>
    <p v-else class="lib-note" style="padding: 24px">{{ t('common.loading') }}</p>
  </div>
</template>
