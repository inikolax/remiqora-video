<script setup lang="ts">
// The heroes tab as a casting, everything on one screen: the heroes on the left (more than one: added, up to three, and
// removed here), the chosen one's approved portrait big with their look beside it, edited in place - the gender, the
// age, the look and the outfit; a look edited after the portrait says so and draws from the look again. Under it «Что
// поменять», split by intent: «Поправить черты» keeps the face and changes a detail (features and the user's own words;
// FLUX.2 edits the portrait, hero.adjust), «Другой человек» gives a new face (new tries from the look, the look written
// anew, an own photo). Krea's and FLUX's tries in a strip: a click compares a try with the approved one - before, after
// and what approving it writes into the look - and approves it from there. «В сценах»: how close the face on each shot
// scene is to the portrait (SFace). The voice is a row of its own (HeroVoice).
// Stage 3 of the creation flow: this is the ONE hero editor for every kind of hero -
// a library actor's copy, a hero from a photo, a hero drawn from words: the face and the full-length picture, the
// name, where the hero comes from (with «Заменить актёра», «Обновить из Библиотеки», «В Библиотеку» - lib/castLib.ts),
// the look, the outfit, «Держать лицо» as a fact, the English in «Профи». The old full form (LookCard «Настроить»)
// is gone: its voice, photo and English parts live here.
import { computed, onMounted, ref, watch } from 'vue'
import { openZoom, vZoom } from '../../lib/zoom'
import { useI18n } from 'vue-i18n'
import Icon from '../Icon.vue'
import PicLoraLine from '../PicLoraLine.vue'
import { api, post } from '../../lib/api'
import { S, banner, h3Ready } from '../../lib/store'
import { P, flushSave, projectCall, scheduleSave } from '../../lib/project'
import { shotPng } from '../../lib/board'
import { GENDERS } from '../../lib/consts'
import HeroKind from './HeroKind.vue'
import HeroVoice from './HeroVoice.vue'
import HelpQ from '../HelpQ.vue'
import FlowPop from '../project/FlowPop.vue'
import { ACTORS, type HeroSource, heroToLibrary, isPro, loadActors, putActor, refreshActor, sourceOf } from '../../lib/castLib'
import { faceUrl, type Actor } from '../../lib/library'
import { fluxBoth, picFams, textFams } from '../../lib/loraCatalog'
import { textName } from '../../lib/drawers'
import type { Plan } from '../../lib/types'

const { t } = useI18n()
const props = defineProps<{ p: Plan }>()
const emit = defineEmits<{ open: [i: number] }>()
const proj = computed(() => P.proj!)
const cast = computed(() => (props.p.cast || []) as Record<string, any>[])
const several = computed(() => props.p.mode === 'several')
const cur = ref(0)
watch(() => cast.value.length, (n) => { if (cur.value >= n) cur.value = Math.max(0, n - 1) })
const c = computed(() => cast.value[cur.value] || {})
// who the hero is (no kind = a person: older plans); age and gender are a person's, an animal's sex shows only when set
const kind = computed<string>(() => c.value.kind || 'person')
const isPerson = computed(() => kind.value === 'person')
const showGender = computed(() => isPerson.value || (!!c.value.gender && c.value.gender !== 'other'))
const showOutfit = ref(false)
watch(cur, () => { showOutfit.value = false })
const file = (f: string) => `/api/projects/${proj.value.id}/files/${encodeURIComponent(f)}`
const photoOf = (x: Record<string, any>) => (x.photo ? file(x.photo) : x.from_photo && proj.value.settings.photo ? `/api/projects/${proj.value.id}/photo` : null)
const nameOf = (x: Record<string, any>, i: number) => x.name || (cast.value.length > 1 ? t('board.cast.heroN', { n: i + 1 }) : x.gender === 'female' && (x.kind || 'person') === 'person' ? t('board.look.heroine') : t('board.look.hero'))
// the scenes a hero is in: with several people their own «who», else all of them
const scenesOf = (i: number) => several.value ? props.p.scenes.filter((s) => (s.who || []).includes(i + 1)).length : props.p.scenes.length

// ---- the look, edited in place (the English follows by «Нарисовать по описанию») ----
const val = (e: Event) => (e.target as HTMLInputElement).value
function setCast(k: string, v: string) {
  const x = cast.value[cur.value]
  if (k === 'age') x.age = Math.max(21, +v || 21)
  else x[k] = v
  if (k === 'kind' && v !== 'person') { x.age = 0; if (x.gender !== 'female' && x.gender !== 'male') x.gender = 'other' }
  if (k === 'kind' && v === 'person' && !x.age) x.age = 30
  if (['ru', 'outfit_ru', 'gender', 'age', 'kind'].includes(k)) {
    x.ru_dirty = true
    if (photoOf(x)) x.photo_stale = true   // the portrait shows the look before the edit
  }
  scheduleSave(); flushSave()
}
// «Своё описание»: the user's words replace the look and the outfit; the writer puts them into English (only by the button)
const ownText = ref('')
const ownErr = ref('')
watch(cur, () => { ownText.value = ''; ownErr.value = '' })
async function ownGo() {
  const text = ownText.value.trim()
  if (!text) { ownErr.value = t('board.cast.ownEmpty'); return }
  ownErr.value = ''
  const x = cast.value[cur.value]
  x.ru = text; x.outfit_ru = ''; x.ru_dirty = true; x.from_user = true
  if (photoOf(x)) x.photo_stale = true
  ownText.value = ''
  await flushSave()
  try { S.jobs = [...S.jobs, await post(`/api/projects/${proj.value.id}/rewrite`, { how: 'looks', scenes: [cur.value] })] } catch (e) { banner((e as Error).message) }
}
const stale = computed(() => !!c.value.photo_stale && !!photoOf(c.value))
const lookBox = ref<HTMLTextAreaElement>()
const toLook = () => { lookBox.value?.focus(); lookBox.value?.scrollIntoView({ block: 'center', behavior: 'smooth' }) }
function addHero() {
  props.p.cast!.push({ kind: 'person', gender: 'female', age: 30, ru: '', outfit_ru: '', en: '', outfit_en: '', ru_dirty: true })
  scheduleSave(); flushSave()
  cur.value = props.p.cast!.length - 1
  banner(t('board.look.added', { n: props.p.cast!.length }), 'info')
}
function delHero() {
  const n = cur.value + 1
  if (!confirm(t('board.look.delAsk', { n }))) return
  props.p.cast!.splice(cur.value, 1)
  for (const sc of props.p.scenes) if (sc.who) sc.who = sc.who.filter((x: number) => x !== n).map((x: number) => (x > n ? x - 1 : x))
  scheduleSave(); flushSave()
}

// ---- the jobs: «Поправить черты», new faces from the look, a description from the photo ----
const job = computed(() => S.jobs.find((j) => (j.kind === 'cast_tries' || j.kind === 'draw') && (j.status === 'running' || j.status === 'queued') && j.params?.project === proj.value.id))
const busy = computed(() => !!job.value)
async function run(path: string, body?: unknown) {
  await flushSave()
  try { S.jobs = [...S.jobs, await post(`/api/projects/${proj.value.id}/cast/${cur.value}/${path}`, body)] } catch (e) { banner((e as Error).message) }
}
const redraw = (n = 4) => run('redraw', { n })
const describe = () => run('describe')
const LIGHT = { id: 'light', keys: ['warm', 'studio'] }
const GROUPS_BY: Record<string, { id: string; keys: string[] }[]> = {
  person: [{ id: 'age', keys: ['younger', 'older'] }, { id: 'hair', keys: ['shorter', 'longer', 'lighter', 'curly'] }, { id: 'face', keys: ['smile', 'makeup', 'softer'] }, LIGHT],
  animal: [{ id: 'size', keys: ['bigger', 'smaller'] }, { id: 'coat', keys: ['fluffier', 'coat'] }, LIGHT],
  creature: [{ id: 'size', keys: ['bigger', 'smaller'] }, { id: 'coat', keys: ['fluffier', 'coat'] }, LIGHT],
  robot: [{ id: 'state', keys: ['newer', 'worn'] }, { id: 'glow', keys: ['glow'] }, LIGHT],
}
const GROUPS = computed(() => GROUPS_BY[kind.value] || GROUPS_BY.person)
const picked = ref<string[]>([])
const own = ref('')
const fixErr = ref('')
watch(cur, () => { picked.value = []; own.value = ''; fixErr.value = ''; sel.value = '' })
const changes = computed(() => picked.value.length + (own.value.trim() ? 1 : 0))
function toggle(k: string) {
  fixErr.value = ''
  picked.value = picked.value.includes(k) ? picked.value.filter((x) => x !== k) : [...picked.value, k]
}
async function adjust() {
  if (!changes.value) { fixErr.value = t('board.cast.fixPickErr'); return }
  await run('adjust', { tweaks: picked.value, text: own.value.trim() })
  picked.value = []; own.value = ''
}
async function upload(f?: File) {
  if (!f) return
  const fd = new FormData()
  fd.append('file', f)
  await projectCall('POST', `/cast/${cur.value}/photo`, fd)   // the description stays the user's call: «Описать по фото»
}

// ---- the tries: newest first; a click compares, «Утвердить» approves ----
const tries = computed(() => [...((c.value.tries || []) as Record<string, any>[])].reverse().filter((x) => x.file !== c.value.photo))
const sel = ref('')
watch(tries, (list) => { if (sel.value && !list.some((x) => x.file === sel.value)) sel.value = '' })
const selTry = computed(() => tries.value.find((x) => x.file === sel.value) || null)
const faultOf = (x: Record<string, any>) => (x.faces > 1 ? t('board.cast.twoFaces') : x.faces === 0 ? t('board.cast.noFace') : '')
const keysOf = (x: Record<string, any>) => (x.tweaks || (x.tweak ? [x.tweak] : [])) as string[]
// what approving a try writes into the look: its features but the light, and the user's own words (hero.change_of)
const changeOf = (x: Record<string, any>) => [...keysOf(x).filter((k) => k !== 'warm' && k !== 'studio').map((k) => t(`board.cast.tweak.${k}`)), ...(x.change_ru ? [x.change_ru] : [])].join(', ')
const isAdjust = (x: Record<string, any>) => keysOf(x).length > 0 || !!x.change_ru
const captionOf = (x: Record<string, any>) => faultOf(x) || (isAdjust(x) ? [...keysOf(x).map((k) => t(`board.cast.tweak.${k}`)), ...(x.change_ru ? [x.change_ru] : [])].join(', ') : t('board.cast.try'))
const diffOf = (x: Record<string, any>) => (!isAdjust(x) ? t('board.cast.newFace') : changeOf(x) ? `+ ${changeOf(x)}` : t('board.cast.lightOnly'))
async function approve(x: Record<string, any>) {
  if (!isAdjust(x) && photoOf(c.value) && scenesOf(cur.value) && !confirm(t('board.cast.approveAsk', { n: scenesOf(cur.value) }))) return
  await projectCall('PUT', `/cast/${cur.value}/pick`, { file: x.file })
  sel.value = ''
}
const drop = async (f: string) => { await projectCall('DELETE', `/cast/${cur.value}/tries/${encodeURIComponent(f)}`); if (sel.value === f) sel.value = '' }

// ---- «В сценах»: loaded when the hero or their photo changes, or a render ends ----
const faces = ref<{ index: number; sim: number | null }[]>([])
const fmin = ref(0.3)
const loadingFaces = ref(false)
async function loadFaces() {
  if (!c.value.photo) { faces.value = []; return }
  loadingFaces.value = true
  try { const r = await api<{ faces: { index: number; sim: number | null }[]; min: number }>(`/api/projects/${proj.value.id}/cast/${cur.value}/faces`); faces.value = r.faces; fmin.value = r.min }
  catch { faces.value = [] } finally { loadingFaces.value = false }
}
watch(() => [cur.value, c.value.photo, proj.value.renders?.[proj.value.settings.quality]?.shots?.length], loadFaces, { immediate: true })
const drift = computed(() => faces.value.filter((x) => x.sim !== null && x.sim < fmin.value).length)
const held = computed(() => faces.value.filter((x) => x.sim !== null && x.sim >= fmin.value).length)
const pct = (x: number) => `${Math.round(x * 100)}%`

// ---- the one hero card: the face and the full length, where the hero comes from, the Library's three ways ----
// the face panel (a library actor's, else the portrait) and the full-length picture beside it when it is another file
const faceSrc = computed(() => (c.value.face ? file(c.value.face) : photoOf(c.value)))
const fullSrc = computed(() => (c.value.face && photoOf(c.value) ? photoOf(c.value) : null))
const src = computed<HeroSource>(() => sourceOf(c.value))
const facts = computed(() => (P.flow?.steps || []).find((x) => x.id === 'cast') || {} as Record<string, any>)
const isLinked = computed(() => ((facts.value.linked || []) as number[]).includes(cur.value))
const isNewer = computed(() => ((facts.value.newer || []) as number[]).includes(cur.value))
const libActor = computed(() => ACTORS.value.find((a) => a.id === c.value.actor) || null)
const roleOf = (i: number) => (i === 0 ? t('cast.roleMain') : t('cast.roleN', { n: i + 1 }))
onMounted(loadActors)
// the name: the hero's own word in the video (the writer and the Library use it)
function setName(e: Event) {
  const v = val(e).trim().slice(0, 60)
  if (v === (c.value.name || '')) return
  cast.value[cur.value].name = v
  scheduleSave(); flushSave()
}
// «Заменить актёра» / «+ Герой из Библиотеки»: the list of the Library's actors in a popover
const pop = ref<HTMLElement | null>(null)
const popFor = ref(0)   // the hero the pick is for (cast.length: a new one)
function openActors(e: Event, i = cur.value) {
  popFor.value = i
  pop.value = pop.value === e.currentTarget ? null : (e.currentTarget as HTMLElement)
  if (!ACTORS.value.length) loadActors()
}
const pickable = computed(() => ACTORS.value.filter((a) => !cast.value.some((x, k) => k !== popFor.value && x.actor === a.id)))
async function pick(a: Actor) {
  pop.value = null
  if (await putActor(popFor.value, a)) cur.value = Math.min(popFor.value, cast.value.length - 1)
}
function addWords() { pop.value = null; addHero() }
const busyLib = ref(false)
async function toLib() { busyLib.value = true; try { await heroToLibrary(cur.value) } finally { busyLib.value = false } }
async function refresh() { busyLib.value = true; try { await refreshActor(cur.value) } finally { busyLib.value = false } }
// «Откуда герой»: the segment says it; pressing another way starts it (the Library's list, a photo, the words)
const photoIn = ref<HTMLInputElement>()
function srcPress(e: Event, s: HeroSource) {
  if (s === 'library') openActors(e)
  else if (s === 'photo') photoIn.value?.click()
  else toLook()
}
// «Держать лицо»: on by itself for a hero with a picture (ref_photo + ref_all); a switch only in «Профи»
const model = computed(() => proj.value.settings.video_model || 'h3')
const holdsFace = computed(() => !!props.p.ref_photo && !!faceSrc.value)
function setRef(k: 'ref_photo' | 'ref_all', e: Event) {
  const on = (e.target as HTMLInputElement).checked
  props.p[k] = on
  if (k === 'ref_photo' && !on) props.p.ref_all = false
  scheduleSave(); flushSave()
}
const pro = isPro()
// «Обновить промт по тексту»: the writer puts the edited look into English - only by this button
async function updatePrompt() {
  await flushSave()
  try { S.jobs = [...S.jobs, await post(`/api/projects/${proj.value.id}/rewrite`, { how: 'looks', scenes: [cur.value] })] } catch (e) { banner((e as Error).message) }
}
</script>

<template>
  <div class="cc" :class="{ solo: cast.length < 2 && !several }" :style="{ '--ar': (proj.settings.aspect || '16:9').replace(':', ' / ') }">
    <!-- the heroes -->
    <aside v-if="cast.length > 1 || several" class="cc-who" :aria-label="t('board.bar.cast')">
      <button v-for="(x, i) in cast" :key="i" type="button" :class="{ on: i === cur }" @click="cur = i">
        <img v-if="photoOf(x)" :src="photoOf(x)!" alt=""><span v-else class="cc-nopic"><Icon name="user" :size="20" /></span>
        <span><b>{{ nameOf(x, i) }}</b><small>{{ t('board.cast.inScenes', scenesOf(i)) }}</small></span></button>
      <button v-if="several && cast.length < 3" type="button" class="cc-add" :aria-expanded="!!pop && popFor === cast.length" @click="openActors($event, cast.length)"><span class="cc-nopic"><Icon name="plus" :size="20" /></span><span><b>{{ t('cast.addHero') }}</b><small>{{ t('cast.addHeroSub') }}</small></span></button>
    </aside>

    <div class="cc-main">
      <article class="hc" :aria-label="nameOf(c, cur)">
        <!-- the face and the full length, or the invitation to draw a portrait -->
        <div v-if="faceSrc" class="hc-pics" :class="{ two: !!fullSrc }">
          <figure class="cc-shot"><img v-zoom :src="faceSrc" :alt="t('cast.faceAlt')">
            <span class="cc-seal" :class="{ stale }"><i><Icon :name="stale ? 'warn' : 'check'" :size="11" /></i>{{ src === 'library' ? t('cast.fromLibShort') : c.drawn ? t('board.cast.approved') : t('board.cast.ownPhoto') }}</span>
            <figcaption>{{ fullSrc ? t('cast.face') : t('cast.portrait') }}<template v-if="faces.length"> · {{ t('board.cast.holds', { k: held, n: faces.length }) }}</template></figcaption></figure>
          <figure v-if="fullSrc" class="cc-shot"><img v-zoom :src="fullSrc" :alt="t('cast.fullAlt')"><figcaption>{{ t('cast.full') }}</figcaption></figure>
        </div>
        <div v-else class="cc-shot cc-empty hc-pics"><Icon name="brush" :size="26" /><b>{{ t('board.cast.noPortrait') }}</b><span>{{ t('board.cast.noPortraitHint') }}</span>
          <button type="button" class="primary" :disabled="busy || !(c.ru || c.en)" @click="redraw()"><Icon name="spark" />{{ t('board.cast.draw4') }}</button></div>

        <div class="cc-info">
          <div class="cc-name">
            <input class="hc-nm" :value="c.name || ''" :placeholder="nameOf(c, cur)" :aria-label="t('cast.name')" maxlength="60" @change="setName">
            <span class="hc-role">{{ roleOf(cur) }}</span>
            <span v-if="src === 'library'" class="hc-badge"><Icon name="folder" :size="13" />{{ t('cast.badge') }}</span>
            <span v-else-if="isLinked" class="hc-badge quiet"><Icon name="folder" :size="13" />{{ t('cast.inLib') }}</span>
            <span class="grow" />
            <button v-if="several && cast.length > 1" type="button" class="ghost" :title="t('board.look.removeHeroTitle')" @click="delHero"><Icon name="trash" />{{ t('board.look.remove') }}</button></div>
          <div class="hc-kind">
            <HeroKind compact :model-value="kind" @update:model-value="setCast('kind', $event)" />
            <select v-if="showGender" class="cc-inl" :aria-label="t('board.look.gender')" :value="c.gender" @change="setCast('gender', val($event))"><option v-for="[k, v] in GENDERS" :key="k" :value="k">{{ v }}</option></select>
            <label v-if="isPerson" class="cc-inl cc-age"><input type="number" min="21" max="99" :aria-label="t('board.look.ageLbl')" :value="c.age || 30" @change="setCast('age', val($event))">{{ t('board.cast.age', c.age || 30).replace(/^\d+\s*/, '') }}</label></div>

          <!-- where the hero comes from: the segment says it, pressing another way starts it -->
          <div class="hc-src"><span class="lbl">{{ t('cast.src') }}</span>
            <span class="seg hc-seg" role="group" :aria-label="t('cast.src')">
              <button v-for="k in (['library', 'photo', 'words'] as HeroSource[])" :key="k" type="button" :aria-pressed="src === k" :class="{ on: src === k }"
                :title="t(`cast.srcTitle.${k}`)" @click="srcPress($event, k)">{{ t(`cast.srcBy.${k}`) }}</button></span>
            <input ref="photoIn" type="file" accept="image/png,image/jpeg,image/webp" hidden @change="upload(($event.target as HTMLInputElement).files?.[0])"></div>
          <p class="hc-srcnote">{{ src === 'library' ? t('cast.noteLib', { name: libActor?.name || c.name || '' }) : src === 'photo' ? t('cast.notePhoto') : faceSrc ? t('cast.noteDrawn') : t('cast.noteWords') }}
            <b v-if="isNewer" class="hc-newer">{{ t('cast.newer') }}</b></p>

          <label class="cc-field"><span>{{ t(`board.cast.lookBy.${kind}`) }}</span><textarea ref="lookBox" rows="3" :placeholder="t(`board.cast.lookPhBy.${kind}`)" :value="c.ru || ''" @change="setCast('ru', val($event))" /></label>
          <label v-if="isPerson || c.outfit_ru || showOutfit" class="cc-field"><span>{{ t('cast.outfitHere') }}</span><textarea rows="2" :placeholder="t('board.cast.outfitPh')" :value="c.outfit_ru || ''" @change="setCast('outfit_ru', val($event))" /></label>
          <button v-if="!isPerson && !c.outfit_ru && !showOutfit" type="button" class="ghost cc-all" @click="showOutfit = true"><Icon name="plus" :size="14" />{{ t('board.cast.addOutfit') }}</button>
          <div v-if="c.ru_dirty" class="hc-dirty"><Icon name="warn" :size="14" /><span>{{ t('cast.dirty') }}</span>
            <button type="button" class="btn" :disabled="busy" @click="updatePrompt"><Icon name="spark" />{{ t('board.look.updatePrompt') }}</button></div>
          <details v-if="pro" class="cc-own"><summary>{{ t('board.look.enAsSent') }}</summary>
            <textarea class="field-in" rows="3" :value="c.en || ''" :aria-label="t('cast.enLook')" @change="setCast('en', val($event))" />
            <textarea class="field-in" rows="2" :value="c.outfit_en || ''" :aria-label="t('cast.enOutfit')" @change="setCast('outfit_en', val($event))" /></details>
          <details class="cc-own"><summary>{{ t('board.cast.own') }}<small>{{ t('board.cast.ownSub') }}</small></summary>
            <textarea v-model="ownText" class="field-in" rows="3" maxlength="1200" :placeholder="t(`board.cast.ownPhBy.${kind}`)" :aria-label="t('board.cast.own')" @input="ownErr = ''" />
            <p v-if="ownErr" class="cc-err" role="alert">{{ ownErr }}</p>
            <div class="cc-own-go"><button type="button" class="btn" :disabled="busy" @click="ownGo"><Icon name="spark" />{{ t('board.cast.ownGo') }}</button><small>{{ t('board.cast.ownNote') }}</small></div></details>
          <div v-if="stale" class="cc-stale"><Icon name="warn" :size="16" /><span>{{ t('board.cast.stale') }}</span>
            <button type="button" class="btn" :disabled="busy" @click="redraw()"><Icon name="spark" />{{ t('board.cast.staleGo') }}</button></div>

          <!-- «Держать лицо»: a fact, a switch only in «Профи» -->
          <template v-if="faceSrc">
            <p v-if="holdsFace" class="hc-ok"><Icon name="check" :size="15" />{{ t('cast.holdOn') }}<small v-if="model !== 'h3'"> · {{ t('cast.holdH3') }}</small></p>
            <p v-else class="hc-off"><Icon name="warn" :size="15" />{{ t('cast.holdOff') }}<small v-if="!pro"> · {{ t('cast.holdPro') }}</small></p>
            <div v-if="pro" class="hc-ref">
              <label class="check-row"><input type="checkbox" :checked="!!p.ref_photo" :disabled="!h3Ready()" @change="setRef('ref_photo', $event)">{{ t('board.look.ref') }} <HelpQ id="look" term="Держать лицо по фото" /></label>
              <label v-if="p.ref_photo" class="check-row sub-check"><input type="checkbox" :checked="!!p.ref_all" @change="setRef('ref_all', $event)">{{ t('board.look.refAll') }} <HelpQ id="look" term="На всех сценах" /></label></div>
          </template>

          <div class="hc-acts">
            <button type="button" class="btn" :disabled="busyLib" :aria-expanded="!!pop && popFor === cur" @click="openActors($event)"><Icon name="user" />{{ src === 'library' ? t('cast.replace') : t('cast.fromLib') }}</button>
            <button v-if="isLinked" type="button" class="btn" :class="{ acc: isNewer }" :disabled="busyLib" :title="t('cast.refreshTitle')" @click="refresh"><Icon name="retake" />{{ t('cast.refresh') }}</button>
            <button v-else type="button" class="btn" :disabled="busyLib || !(c.ru || c.en || c.photo)" :title="t('cast.toLibTitle')" @click="toLib"><Icon name="folder" />{{ t('cast.toLib') }}</button>
          </div>
          <p class="hc-rule">{{ t('cast.rule') }}</p>
        </div>
      </article>

      <!-- what to change: the same face, or another person -->
      <section class="cc-change" :aria-label="t('board.cast.change')">
        <div class="cc-h"><b>{{ t('board.cast.change') }}</b><span class="grow" />
          <span v-if="job" class="cc-busy"><i class="spin" />{{ (job.progress as any)?.message || t('status.drawing') }}</span></div>
        <div class="cc-ways">
          <div class="cc-way fix">
            <b><Icon name="sliders" />{{ t('board.cast.fix') }}</b><span class="sub">{{ t('board.cast.fixSub') }}</span>
            <template v-if="photoOf(c)">
              <div v-for="g in GROUPS" :key="g.id" class="cc-grp"><span>{{ t(`board.cast.group.${g.id}`) }}</span>
                <div><button v-for="k in g.keys" :key="k" type="button" class="cc-chip" :aria-pressed="picked.includes(k)" @click="toggle(k)">{{ t(`board.cast.chip.${k}`) }}</button></div></div>
              <input v-model="own" class="field-in" maxlength="200" :placeholder="t('board.cast.ownPh')" @input="fixErr = ''">
              <p v-if="fixErr" class="cc-err" role="alert">{{ fixErr }}</p>
              <button type="button" class="btn cc-go" :disabled="busy" @click="adjust"><Icon name="brush" />{{ changes ? t('board.cast.fixGo', changes) : t('board.cast.fixPick') }}</button>
              <small>{{ t('board.cast.fixNote') }}</small>
            </template>
            <p v-else class="sub">{{ t('board.cast.fixNeedsPhoto') }}</p>
          </div>
          <div class="cc-way">
            <b><Icon name="users" />{{ t(`board.cast.otherBy.${kind}`) }}</b><span class="sub">{{ t('board.cast.personSub') }}</span>
            <div class="cc-row"><Icon name="shuffle" /><span>{{ t('board.cast.newFaces') }}</span>
              <button type="button" class="btn" :disabled="busy || !(c.ru || c.en)" @click="redraw()"><Icon name="spark" />{{ t('board.cast.newFacesGo') }}</button></div>
            <div class="cc-row"><Icon name="pen" /><span>{{ t('board.cast.rewrite') }}<small>{{ t('board.cast.rewriteSub') }}</small></span>
              <button type="button" class="btn" @click="toLook">{{ t('board.cast.rewriteGo') }}</button></div>
            <div class="cc-row"><Icon name="image" /><span>{{ t('board.cast.upload') }}<small>{{ t('board.cast.uploadSub') }}</small></span>
              <label class="btn" style="cursor:pointer">{{ t('board.cast.uploadGo') }}<input type="file" accept="image/png,image/jpeg,image/webp" hidden @change="upload(($event.target as HTMLInputElement).files?.[0])"></label></div>
            <div v-if="c.photo || c.from_photo" class="cc-row"><Icon name="face" /><span>{{ t('board.look.describe') }}<small>{{ t('board.look.describeTitle') }}</small></span>
              <button type="button" class="btn" :disabled="busy" @click="describe"><Icon name="spark" />{{ t('board.look.describe') }}</button></div>
          </div>
        </div>
        <PicLoraLine :models="picFams()" :hint="t(!textFams().length ? 'loraset.heroHintNone' : fluxBoth() ? 'loraset.heroHintFlux' : 'loraset.heroHint', { m: textName() })" />
      </section>

      <!-- the tries: a click compares, the approve is in the comparison -->
      <section v-if="photoOf(c) || tries.length" class="cc-strip">
        <div class="cc-h"><b>{{ t('board.cast.tries') }}</b><span>{{ t('board.cast.triesSel') }}</span></div>
        <div class="cc-tries">
          <figure v-if="photoOf(c)" class="cc-try on"><img v-zoom :src="photoOf(c)!" alt=""><figcaption>{{ t('board.cast.approvedShort') }}</figcaption></figure>
          <figure v-for="x in tries" :key="x.file" class="cc-try" :class="{ bad: faultOf(x), sel: x.file === sel }">
            <button type="button" class="cc-pick" :aria-pressed="x.file === sel" @click="sel = x.file === sel ? '' : x.file"><img :src="file(x.file)" alt="" loading="lazy"></button>
            <button type="button" class="cc-drop" :aria-label="t('board.cast.drop')" :title="t('board.cast.drop')" @click="drop(x.file)"><Icon name="close" :size="13" /></button>
            <button type="button" class="cc-zoom" :aria-label="t('zoom.open')" :title="t('zoom.open')" @click="openZoom(file(x.file))"><Icon name="expand" :size="12" /></button>
            <figcaption>{{ captionOf(x) }}</figcaption></figure>
        </div>
        <div v-if="selTry" class="cc-cmp">
          <figure><img v-if="photoOf(c)" v-zoom :src="photoOf(c)!" alt=""><span v-else class="cc-nopic"><Icon name="user" :size="22" /></span><figcaption>{{ t('board.cast.was') }}</figcaption></figure>
          <figure class="now"><img v-zoom :src="file(selTry.file)" alt=""><figcaption>{{ t('board.cast.now') }}</figcaption></figure>
          <div class="cc-cmp-t"><span class="lbl">{{ t('board.cast.inLook') }}</span><p :class="{ add: isAdjust(selTry) && changeOf(selTry) }">{{ diffOf(selTry) }}</p>
            <p v-if="faultOf(selTry)" class="cc-err">{{ faultOf(selTry) }}</p>
            <div class="acts"><button type="button" class="btn cc-ok" @click="approve(selTry)"><Icon name="check" />{{ t('board.cast.approve') }}</button>
              <button type="button" class="btn" @click="drop(selTry.file)">{{ t('board.cast.drop') }}</button></div></div>
        </div>
      </section>

      <!-- the face in the shot scenes -->
      <section v-if="c.photo" class="cc-strip">
        <div class="cc-h"><b>{{ t('board.cast.inShot') }}</b>
          <span>{{ loadingFaces ? t('board.cast.checking') : faces.length ? (drift ? t('board.cast.drift', drift) : t('board.cast.allHold')) : t('board.cast.noneShot') }}</span></div>
        <div v-if="faces.length" class="cc-scenes">
          <button v-for="x in faces" :key="x.index" type="button" class="cc-sc" :class="{ drift: x.sim !== null && x.sim < fmin }" :title="t('board.cast.toScene', { n: x.index + 1 })" @click="emit('open', x.index)">
            <img v-if="shotPng(x.index)" :src="shotPng(x.index)!" alt="" loading="lazy">
            <span><span>{{ t('idea.sceneN', { n: x.index + 1 }) }}</span><b>{{ x.sim === null ? t('board.cast.noFaceShort') : x.sim < fmin ? t('board.cast.other') : pct(x.sim) }}</b></span></button>
        </div>
      </section>

      <!-- the voice: a row of its own, its form under it -->
      <details class="cc-voice"><summary><Icon name="music" /><b>{{ t('board.cast.voice') }}</b><span>{{ c.voice ? c.voice.name : t('board.cast.noVoice') }}</span><span class="grow" /><span class="btn">{{ t('board.cast.voiceSet') }}</span></summary>
        <HeroVoice :p="p" :i="cur" /></details>

      <FlowPop :anchor="pop" :label="t('cast.popLabel')" @close="pop = null">
        <h4 class="pp-h">{{ t('cast.popH') }}</h4>
        <p v-if="!pickable.length" class="pp-empty">{{ t('cast.popNone') }}</p>
        <button v-for="a in pickable" :key="a.id" type="button" class="pp-o" :aria-pressed="a.id === cast[popFor]?.actor" @click="pick(a)">
          <img v-if="faceUrl(a)" :src="faceUrl(a)" alt=""><span v-else class="pp-nopic"><Icon name="user" :size="14" /></span>{{ a.name }}<small>{{ t(`board.kind.${a.kind || 'person'}`) }}</small></button>
        <template v-if="popFor === cast.length">
          <h4 class="pp-h">{{ t('cast.popOr') }}</h4>
          <button type="button" class="pp-o" @click="addWords"><Icon name="pen" :size="16" />{{ t('cast.popWords') }}</button></template>
        <router-link class="pp-o pp-link" to="/library"><Icon name="plus" :size="16" />{{ t('cast.popCreate') }}</router-link>
      </FlowPop>
    </div>
  </div>
</template>
