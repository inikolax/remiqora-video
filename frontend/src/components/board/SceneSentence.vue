<script setup lang="ts">
// «Сцена подробно»'s right side: the same sentence as the scene's row in «Сценарий», one
// row under another - Кто / Где / Что происходит / Как снято / Начало / Реплики, in «Профи» «Только для этой сцены»
// (the scene's own model, its own LoRA, «Починить лица», the frame it comes to on LTX) and the prompt in English folded;
// at the foot «Ещё дубль», pin, delete. Every row is a field the plan has (lib/sceneSentence.ts); who, where and how
// rebuild the prompt by themselves on the save, the action's words wait for «Обновить промт» (the writer).
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import Icon from '../Icon.vue'
import HelpQ from '../HelpQ.vue'
import SceneAngles from './SceneAngles.vue'
import SceneTakes from './SceneTakes.vue'
import { S, banner } from '../../lib/store'
import { api, post } from '../../lib/api'
import { P, liveWriter, projectCall, rewrite, scheduleSave } from '../../lib/project'
import { canUndoRewrite, forgetRewrite, isRaw, moreTake, openerOf, removeScenes, rewriteScene, taking, undoRewriteOf } from '../../lib/board'
import { APERTURES, CAMERAS, EMOTIONS, FRAMINGS, HOW_RU, LENSES, LINE_WORDS } from '../../lib/consts'
import { CAMERA_IDS, FRAMING_IDS, heroLabel, heroPic, lensOf, nobody, placeOf, placesOf, secsOf, setHow, setPlace, toggleWho, whoOf } from '../../lib/sceneSentence'
import { isPro } from '../../lib/castLib'
import type { Plan, Scene } from '../../lib/types'

const { t } = useI18n()
const props = defineProps<{ p: Plan; s: Scene }>()
const proj = computed(() => P.proj || ({ id: "", settings: {} } as any))
const pro = isPro()
const writer = computed(() => liveWriter(proj.value.id))
const busy = computed(taking)
const val = (e: Event) => (e.target as HTMLInputElement).value
// «Объектив», «Диафрагма», «Эмоция»: 'none' («не задано») takes the field away - nothing goes into the prompt
const setPick = (k: string, v: string) => { if (v === 'none') delete props.s[k]; else props.s[k] = v; scheduleSave() }
const angleOpen = ref(false)   // «6 ракурсов» under the first frame (SceneAngles.vue)
const w = computed(() => whoOf(props.p, props.s))
const pl = computed(() => placeOf(props.p, props.s))

// ---- что происходит
function setRu(e: Event) {
  const v = val(e)
  if (v === props.s.ru) return
  Object.assign(props.s, { ru: v, ru_dirty: true, source: 'user', locked: true })
  forgetRewrite(props.s)
  scheduleSave()
}
function rewriteIt(how: 'improve' | 'variant') {
  const x = props.s
  if ((x.locked || x.source === 'user') && !confirm(t('board.insp.rewriteOwnAsk', { n: x.index + 1 }))) return
  rewriteScene(x, how)
}

// ---- Начало: goes on from a scene before, anew from its own first frame, or from my photo
const isFrame = computed(() => !!props.s.start_photo && props.s.start_photo.startsWith('frame_'))
const startVal = computed(() => (props.s.kind === 'continue' ? 'continue' : props.s.start_photo && !isFrame.value ? 'photo' : 'new'))
const fromN = computed(() => ((props.s.from && props.p.scenes.find((x) => x.id === props.s.from)?.index) ?? props.s.index - 1) + 1)
const photoIn = ref<HTMLInputElement>()
function setStart(v: 'continue' | 'new' | 'photo') {
  if (v === 'photo') { photoIn.value?.click(); return }
  props.s.kind = v
  if (v === 'new') delete props.s.from
  scheduleSave()
}
function startFile(f?: File) {
  if (!f) return
  const fd = new FormData()
  fd.append('file', f)
  if (props.s.kind !== 'new') { props.s.kind = 'new'; delete props.s.from }
  projectCall('POST', `/scenes/${props.s.index}/start`, fd)
}
const framing = computed(() => S.jobs.some((j) => j.kind === 'frame' && (j.status === 'running' || j.status === 'queued') && j.params?.project === proj.value.id))
async function drawFrame() {
  try { S.jobs = [...S.jobs, await post(`/api/projects/${proj.value.id}/scenes/${props.s.index}/start/draw`, {})] } catch (e) { banner((e as Error).message) }
}
const fileUrl = (f: string) => `/api/projects/${proj.value.id}/files/${f}`

// ---- Реплики
const speakers = computed(() => (props.p.mode === 'none' ? [] : props.p.mode === 'several' ? w.value.list : [1]))
const lineOf = (n: number) => (props.s.lines || []).find((l: any) => l.who === n) || { who: n, text: '', how: '' }
function setLine(n: number, k: 'text' | 'how', v: string) {
  const lines = (props.s.lines || []).filter((l: any) => l.who !== n)
  const ln = { ...lineOf(n), [k]: k === 'text' ? v.trim() : v }
  if (ln.text) lines.push(ln)
  props.s.lines = lines.sort((a: any, b: any) => speakers.value.indexOf(a.who) - speakers.value.indexOf(b.who))
  scheduleSave()
}
const words = computed(() => (props.s.lines || []).reduce((a: number, l: any) => a + (l.text || '').split(/\s+/).filter(Boolean).length, 0))
const lineWords = computed(() => Math.round(LINE_WORDS * (props.p.scene_seconds ? Math.round(secsOf(props.s)) : 5) / 5))

// ---- «Только для этой сцены» (Профи)
const models = computed(() => S.cfg?.video_models || [])
const videoModel = computed(() => models.value.find((x) => x.id === (proj.value.settings.video_model || 'h3')))
const opener = computed(() => openerOf(props.p, props.s) || props.s)
const model = computed(() => models.value.find((x) => x.id === opener.value.model) || videoModel.value)
function setModel(id: string) { if (id) props.s.model = id; else delete props.s.model; scheduleSave() }
function setFaces(on: boolean) { if (on) props.s.facefix = { mode: 'far', strength: 1 }; else delete props.s.facefix; scheduleSave() }
function endFile(f?: File) {
  if (!f) return
  const fd = new FormData()
  fd.append('file', f)
  projectCall('POST', `/scenes/${props.s.index}/end`, fd)
}

// ---- the prompt (EN): what the scene's model gets
const sent = ref<{ model: string; name: string; text: string } | null>(null)
const enOpen = ref(false)
async function loadSent() {
  if (!enOpen.value || isRaw(props.s)) return
  try { sent.value = await api(`/api/projects/${proj.value.id}/scenes/${props.s.index}/prompt`) } catch { sent.value = null }
}
watch(() => [enOpen.value, props.s.index, props.s.prompt, props.s.model], loadSent)
function setBeats(e: Event) {
  const beats = val(e).split('\n').map((b) => b.trim()).filter(Boolean)
  if (beats.join('\n') === (props.s.beats_en || []).join('\n')) return
  Object.assign(props.s, { beats_en: beats, source: 'user', locked: true })
  forgetRewrite(props.s)
  scheduleSave()
}
const toRaw = () => { Object.assign(props.s, { raw: props.s.prompt || '', locked: true, source: 'user' }); delete props.s.raw_ru; scheduleSave() }

function del() {
  if (!confirm(t('board.insp.delAsk', { n: props.s.index + 1 }))) return
  const i = props.s.index
  removeScenes(props.p, new Set([i]))
  P.sel = Math.max(0, i - 1)
  scheduleSave()
}
</script>

<template>
  <section class="ss" :aria-label="t('scn.sentence')">
    <!-- Кто -->
    <div v-if="p.mode !== 'none'" class="ss-r"><b>{{ t('scn.who') }}</b><div class="ss-v">
      <template v-for="(_c, k) in (p.cast || [])" :key="k">
        <button v-if="w.editable" type="button" class="sr-tok" :aria-pressed="!w.everyone && w.list.includes(k + 1)" @click="toggleWho(p, s, k + 1)">
          <img v-if="heroPic(p, k)" :src="heroPic(p, k)!" alt="">{{ heroLabel(p, k) }}</button>
        <span v-else-if="w.list.includes(k + 1)" class="sr-tok ro"><img v-if="heroPic(p, k)" :src="heroPic(p, k)!" alt="">{{ heroLabel(p, k) }}</span></template>
      <button v-if="p.mode === 'one' && w.editable" type="button" class="sr-tok" :aria-pressed="!w.list.length" @click="nobody(s)">{{ t('scn.nobodyShort') }}</button>
      <span v-if="!w.editable" class="ss-note">{{ t('scn.asSceneLong', { n: (w.from ?? 0) + 1 }) }}</span>
      <span v-else-if="p.mode === 'several' && w.everyone" class="ss-note">{{ t('scn.everyone') }}</span></div></div>
    <!-- Где -->
    <div class="ss-r"><b>{{ t('scn.where') }}</b><div class="ss-v">
      <select v-if="pl.own && placesOf(p).length" class="field-in ss-sel" :value="s.place || ''" :aria-label="t('scn.where')" @change="setPlace(s, val($event) || null)">
        <option value="">{{ t('scn.noPlaceOpt') }}</option><option v-for="x in placesOf(p)" :key="x.id" :value="x.id">{{ x.name_ru || x.en }}</option></select>
      <span v-else class="sr-tok ro"><Icon name="pin" :size="14" />{{ pl.place?.name_ru || pl.words || t('scn.noPlace') }}</span>
      <span v-if="!pl.own" class="ss-note">{{ t('scn.asSceneLong', { n: (pl.from ?? 0) + 1 }) }}</span>
      <span v-else-if="pl.words" class="ss-note" :title="pl.words">{{ pl.words }}</span></div></div>
    <!-- Что происходит -->
    <div class="ss-r"><b>{{ t('scn.what') }}</b><div class="ss-v">
      <textarea v-if="!isRaw(s)" class="field-in ss-what" rows="3" :value="s.ru" :aria-label="t('scn.what')" @change="setRu" />
      <p v-else class="ss-note">{{ t('scn.raw') }}</p>
      <template v-if="!p.manual && !isRaw(s)">
        <button type="button" class="btn" :disabled="!!writer" @click="rewriteIt('improve')"><Icon name="spark" />{{ t('board.improve') }}</button>
        <button type="button" class="btn" :disabled="!!writer" @click="rewriteIt('variant')"><Icon name="shuffle" />{{ t('board.variant') }}</button>
        <button v-if="canUndoRewrite(s)" type="button" class="btn" :disabled="!!writer" @click="undoRewriteOf(s)"><Icon name="back" :size="14" />{{ t('board.insp.undoRewriteLong') }}</button></template>
      <span v-if="s.ru_dirty" class="ss-note warn"><Icon name="warn" :size="13" />{{ t('scn.promptOldLong') }}
        <button type="button" class="btn" :disabled="!!writer" @click="rewrite('translate', [s.index])"><Icon name="spark" />{{ t('scn.promptUpdate') }}</button></span>
      <span v-else-if="s.locked" class="ss-note">{{ t('scn.pinnedNote') }}</span></div></div>
    <!-- Как снято -->
    <div class="ss-r"><b>{{ t('scn.how') }}</b><div class="ss-v">
      <!-- seven sizes (prompts.FRAMING): a list, not a row of buttons -->
      <label class="ss-cam"><span class="lbl">{{ t('scn.pop.framing') }}</span><select class="field-in ss-sel" :value="s.framing || 'medium'" @change="setHow(p, s, 'framing', val($event))"><option v-for="k in FRAMING_IDS" :key="k" :value="k">{{ FRAMINGS[k] }}</option></select></label>
      <label class="ss-cam"><span class="lbl">{{ t('scn.pop.camera') }}</span><select class="field-in ss-sel" :value="s.camera || 'static'" @change="setHow(p, s, 'camera', val($event))"><option v-for="k in CAMERA_IDS" :key="k" :value="k">{{ CAMERAS[k] }}</option></select></label>
      <span v-if="lensOf(p, s).length > 1" class="seg ss-seg" role="group" :aria-label="t('scn.pop.length')"><button v-for="x in lensOf(p, s)" :key="x" type="button" :class="{ on: secsOf(s) === x }" :aria-pressed="secsOf(s) === x" @click="setHow(p, s, 'seconds', x)">{{ x }} {{ t('common.s') }}</button></span>
      <span v-else class="ss-note">{{ p.clip ? t('scn.clipLen') : t('scn.lenOf', { s: secsOf(s) }) }}</span>
      <label class="ss-cam"><span class="lbl">{{ t('board.cameraBox.lens') }} <HelpQ id="inspector" term="Объектив" /></span><select class="field-in ss-sel" :value="s.lens || 'none'" @change="setPick('lens', val($event))"><option v-for="(v, k) in LENSES" :key="k" :value="k">{{ v }}</option></select></label>
      <label class="ss-cam"><span class="lbl">{{ t('board.cameraBox.aperture') }} <HelpQ id="inspector" term="Диафрагма" /></span><select class="field-in ss-sel" :value="s.aperture || 'none'" @change="setPick('aperture', val($event))"><option v-for="(v, k) in APERTURES" :key="k" :value="k">{{ v }}</option></select></label>
      <label v-if="p.mode !== 'none'" class="ss-cam"><span class="lbl">{{ t('board.cameraBox.emotion') }} <HelpQ id="inspector" term="Эмоция" /></span><select class="field-in ss-sel" :value="s.emotion || 'none'" @change="setPick('emotion', val($event))"><option v-for="(v, k) in EMOTIONS" :key="k" :value="k">{{ v }}</option></select></label>
      <span v-if="(s.lens || s.aperture) && (s.kind === 'continue' || s.start_photo)" class="ss-note">{{ t('board.cameraBox.fromPicture') }}</span>
      <span class="ss-note ok"><Icon name="check" :size="13" />{{ t('scn.howAuto') }}</span></div></div>
    <!-- Начало -->
    <div class="ss-r"><b>{{ t('scn.start') }}</b><div class="ss-v">
      <span class="seg ss-seg" role="group" :aria-label="t('scn.start')">
        <button v-if="s.index > 0" type="button" :class="{ on: startVal === 'continue' }" :aria-pressed="startVal === 'continue'" @click="setStart('continue')">{{ t('scn.startCont', { n: fromN }) }}</button>
        <button type="button" :class="{ on: startVal === 'new' }" :aria-pressed="startVal === 'new'" @click="setStart('new')">{{ t('scn.startNew') }}</button>
        <button type="button" :class="{ on: startVal === 'photo' }" :aria-pressed="startVal === 'photo'" @click="setStart('photo')">{{ t('scn.startPhoto') }}</button></span>
      <input ref="photoIn" type="file" accept="image/png,image/jpeg,image/webp" hidden @change="startFile(($event.target as HTMLInputElement).files?.[0])">
      <span class="ss-note"><template v-if="s.kind === 'continue'"><Icon name="link" :size="13" /> {{ t('scn.startContSay', { n: fromN }) }}</template>
        <template v-else-if="s.start_photo">{{ isFrame ? t('board.insp.frameDrawn') : t('board.insp.startsFromPhoto') }}</template>
        <template v-else>{{ t('board.insp.textOnly') }}</template></span>
      <div v-if="s.kind === 'new'" class="ss-start">
        <img v-if="s.start_photo" :src="fileUrl(s.start_photo)" :alt="t('board.insp.firstFrameAlt', { n: s.index + 1 })">
        <button v-if="p.mode !== 'none' && !isRaw(s)" type="button" class="btn" :disabled="framing" :title="t('board.insp.drawFrameTitle')" @click="drawFrame"><Icon name="spark" />{{ isFrame ? t('board.insp.drawFrameAgain') : t('board.insp.drawFrame') }}</button>
        <button v-if="s.start_photo" type="button" class="btn" :aria-expanded="angleOpen" :title="t('board.angles.btnTitle')" @click="angleOpen = !angleOpen"><Icon name="retake" />{{ t('board.angles.btn') }}</button>
        <button v-if="s.start_photo" type="button" class="btn" @click="projectCall('DELETE', `/scenes/${s.index}/start`)"><Icon name="close" />{{ t('board.look.remove') }}</button></div>
      <SceneAngles v-if="s.kind === 'new' && s.start_photo" :s="s" :open="angleOpen" /></div></div>
    <!-- Реплики -->
    <div v-if="p.mode !== 'none' && !isRaw(s)" class="ss-r"><b>{{ t('scn.lines') }}</b><div class="ss-v ss-talk">
      <p v-if="!speakers.length" class="ss-note">{{ t('board.insp.markWho') }}</p>
      <div v-for="n in speakers" :key="n" class="ss-say"><span class="sr-tok ro"><img v-if="heroPic(p, n - 1)" :src="heroPic(p, n - 1)!" alt="">{{ heroLabel(p, n - 1) }}</span>
        <input class="field-in" :value="lineOf(n).text" :placeholder="t('scn.silent')" :aria-label="t('board.insp.says', { n })" @change="setLine(n, 'text', val($event))">
        <select class="field-in ss-how" :value="lineOf(n).how" :aria-label="t('board.insp.how')" @change="setLine(n, 'how', val($event))"><option v-for="[k, l] in HOW_RU" :key="k" :value="k">{{ l }}</option></select></div>
      <span v-if="speakers.length" class="ss-note" :class="{ warn: words > lineWords }">{{ t('board.insp.words', { n: words, max: lineWords }) }}</span>
      <button v-if="speakers.length" type="button" class="btn" :disabled="!!writer" :title="t('board.insp.inventTitle')" @click="rewrite('lines', [s.index])"><Icon name="spark" />{{ t('board.insp.invent') }}</button></div></div>
    <!-- Только для этой сцены (Профи) -->
    <div v-if="pro" class="ss-r"><b>{{ t('scn.only') }}</b><div class="ss-v ss-only">
      <label v-if="s.kind === 'new'" class="ss-cam"><span class="lbl">{{ t('idea.model') }} <HelpQ id="inspector" term="Модель сцены" /></span>
        <select class="field-in ss-sel" :value="s.model || ''" @change="setModel(val($event))"><option value="">{{ t('board.insp.asVideoOpt', { m: videoModel?.name }) }}</option>
          <option v-for="m in models.filter((x) => !x.imported || x.id === s.model)" :key="m.id" :value="m.id">{{ m.name }}</option></select></label>
      <span v-else-if="opener.model" class="ss-note">{{ t('board.insp.chainModel', { m: model?.name, n: opener.index + 1 }) }}</span>
      <div class="ss-sub"><SceneTakes :s="s" lora-only /></div>
      <label v-if="p.mode !== 'none'" class="check-row"><input type="checkbox" :checked="!!s.facefix" @change="setFaces(($event.target as HTMLInputElement).checked)">{{ t('board.insp.facesOn') }} <small class="muted">· {{ t('board.insp.facesSub') }}</small></label>
      <div v-if="model?.ends || s.end_photo" class="ss-start"><span class="lbl">{{ t('board.insp.lastFrame') }}</span>
        <img v-if="s.end_photo" :src="fileUrl(s.end_photo)" :alt="t('board.card.lastFrame', { n: s.index + 1 })">
        <label class="btn" style="cursor:pointer"><Icon name="image" />{{ s.end_photo ? t('board.insp.otherFrame') : t('board.insp.comeToFrame') }}<input type="file" accept="image/png,image/jpeg,image/webp" hidden @change="endFile(($event.target as HTMLInputElement).files?.[0])"></label>
        <button v-if="s.end_photo" type="button" class="btn" @click="projectCall('DELETE', `/scenes/${s.index}/end`)"><Icon name="close" />{{ t('board.look.remove') }}</button></div>
      <span class="ss-note">{{ t('scn.onlyNote') }}</span></div></div>
    <!-- the prompt in English, folded -->
    <details v-if="pro && !isRaw(s)" class="ss-en" @toggle="enOpen = ($event.target as HTMLDetailsElement).open"><summary>{{ t('scn.prompt') }}</summary>
      <label><span class="lbl">{{ t('board.insp.beats') }} <small>{{ t('board.insp.beatsSub') }}</small></span>
        <textarea class="field-in" rows="4" :value="(s.beats_en || []).join('\n')" @change="setBeats" /></label>
      <pre v-if="!sent || sent.model === 'h3'">{{ s.prompt }}</pre>
      <template v-else><span class="lbl">{{ t('board.insp.gets', { m: sent.name }) }}</span><pre>{{ sent.text }}</pre></template>
      <button type="button" class="btn" @click="toRaw"><Icon name="pen" />{{ t('scn.ownPrompt') }}</button></details>
    <div class="ss-foot">
      <button type="button" class="btn grad" :disabled="busy" :title="t('board.takes.moreTitle')" @click="moreTake(s)"><Icon name="plus" />{{ busy ? t('board.takes.taking') : t('board.takes.more') }}</button>
      <button v-if="!isRaw(s)" type="button" class="btn" :aria-pressed="!!s.locked" @click="s.locked = !s.locked; scheduleSave()"><Icon name="lock" :size="14" />{{ s.locked ? t('board.unpin') : t('board.pin') }}</button>
      <span class="grow" />
      <button type="button" class="btn danger" :disabled="p.scenes.length < 2" @click="del"><Icon name="trash" />{{ t('board.insp.delete') }}</button></div>
  </section>
</template>
