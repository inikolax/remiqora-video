<script setup lang="ts">
// The plan in detail, under the plan's line (PlanLine.vue «Настроить план»): the ribbon of
// the six steps (lib/flow.ts: Сценарий → Состав → Места → Кадры → Съёмка → Монтаж) - the same ribbon (FlowRibbon.vue)
// the video's screen shows: each step's tile, fact and time (the server's estimate, POST /api/autopilot/estimate), a step
// that does not run struck through, one the studio stops at marked (the estimate's `stops_at`, the same rule the job
// follows). «Профи»: a step opens its own settings under the ribbon - the writer or «я сам» and who is in the frame; the
// hero's tries and the hero in words; the places; the frames; the LoRA of each picture step and of the video; the music.
// Under them «Спрашивать меня: никогда · на ключевых шагах · на каждом шаге» (lib/flow.ts Stops, the field the request
// sends) and, in «Профи», «Шаги | Узлы» (remembered): the same plan as the nodes the canvas will get (FlowNodes.vue).
import { computed, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import Icon from '../Icon.vue'
import HelpQ from '../HelpQ.vue'
import FlowRibbon from '../FlowRibbon.vue'
import FlowNodes from './FlowNodes.vue'
import RouteLora from '../RouteLora.vue'
import HeroKind from '../board/HeroKind.vue'
import ActorRows from './ActorRows.vue'
import { S, loadKreaLoras, loadLoras, lorasFor } from '../../lib/store'
import { MODES } from '../../lib/consts'
import { mins } from '../../lib/format'
import { L } from '../../lib/looks'
import { attachedRows, familyOf, fluxBoth, loadCatalog, textFams, type Attach } from '../../lib/loraCatalog'
import { FLOW_IDS, STOPS, type FlowStep, flowSecs } from '../../lib/flow'
import { injectHome } from '../../lib/useHome'

const h = injectHome()
const { t } = useI18n()
const f = h.f
const pro = computed(() => h.mode === 'pro')

// ---- the ribbon
const secs = computed(() => flowSecs(h.est))
const time = (s: FlowStep) => (secs.value[s] != null ? `${mins(secs.value[s]!)}` : '')
const ready = computed(() => h.castReady)   // Library actors: «Состав» comes ready
// «Актёры» in «Состав»: the cast's chips and the Library's list right here - the same f.actors the field's «Герой» fills
// (useHome pickActor / dropActor), its own small search; the list opens on «+ из Библиотеки» and closes on a pick
const castOpen = ref(false)
const castQ = ref('')
const castRows = computed(() => h.actorsFor(castQ.value).slice(0, 40))
function openCast() { castOpen.value = !castOpen.value; if (castOpen.value) { castQ.value = ''; h.loadActors() } }
function pickCast(a: Parameters<typeof h.pickActor>[0]) { if (h.actorOk(a) && h.pickActor(a)) castOpen.value = false }
const runs = computed(() => h.runsFlow)
const scenes = computed(() => (h.est ? t('flow.fact.scenes', { n: h.est.scenes }, h.est.scenes) : ''))
function fact(s: FlowStep): string {
  if (!h.what) return t('flow.fact.idle')
  const tm = time(s), with_ = (x: string) => [x, tm && `≈ ${tm}`].filter(Boolean).join(' · ')
  switch (s) {
    case 'script': return h.own ? t('flow.fact.own') : with_(scenes.value)
    case 'cast': return ready.value ? t('flow.fact.castReady') : !runs.value.cast
      ? t(h.own ? 'flow.fact.skipped' : h.what === 'story_start' && h.photo && h.hero ? 'flow.fact.castPhoto' : 'flow.fact.castOff') : with_(t('flow.fact.castTries'))
    case 'places': case 'frames': return runs.value[s] ? with_('') : t('flow.fact.skipped')
    case 'shoot': return runs.value.shoot ? with_(scenes.value) : t('flow.fact.skipped')
    default: return runs.value.edit ? with_('') : t('flow.fact.skipped')
  }
}
const items = computed(() => FLOW_IDS.map((s) => ({
  id: s, name: t(`flow.step.${s}`), fact: fact(s),
  st: h.flowSt[s],
  title: h.flowSt[s] === 'stop' ? t('flow.stopMark') : undefined,
})))
function press(s: FlowStep) { if (pro.value) h.toggleStep(s) }

// ---- the panels' LoRA (as the route's steps kept them): the video's in «Съёмка» (its model's own), Krea 2's in
// «Состав» (or «Места» when the hero is off), FLUX.2 Klein's in «Кадры»
type K = 'video' | 'krea' | 'moss' | 'flux2'
const listOf = (k: K) => (k === 'video' ? f.loras || [] : f.picLoras?.[k] || [])
function setList(k: K, v: any[]) {
  if (k === 'video') h.set('loras', v)
  else h.set('picLoras', { ...(f.picLoras || {}), [k]: v })
}
const modelName = computed(() => h.est?.model || (S.cfg?.video_models || []).find((m) => m.id === h.videoId)?.name || h.videoId)
const loraLabel = (k: K) => (k === 'video' ? t('home.loraFor', { model: modelName.value }) : t(`loraset.${k === 'flux2' && fluxBoth() ? 'flux2All' : k}`))
// a new model: the video LoRA of another model's library go, and a line says which
const dropped = ref('')
watch(() => h.videoId, (m, was) => {
  const cur = f.loras || []
  if (!was || m === was || !S.loras.length || !cur.length) return
  const fit = new Set(lorasFor(m).map((l) => l.id))
  const gone = cur.filter((u) => !fit.has(u.id))
  if (!gone.length) return
  h.set('loras', cur.filter((u) => fit.has(u.id)))
  dropped.value = t('home.loraDropped', { list: gone.map((u) => u.name).join(', '), model: modelName.value })
})
onMounted(() => { if (!S.loras.length) loadLoras(); loadKreaLoras(); loadCatalog() })
// what comes by itself (stage 4): the chosen «Мой вид»'s style LoRA and the cast actors' character LoRA - applied when
// the video's model is their family, else a line says it is not
const autoLoras = computed(() => {
  const fam = familyOf(h.videoId)
  const lk = L.mine.find((m) => m.id === h.choice.look)
  const out = [...attachedRows(lk?.loras).map((r) => ({ ...r, from: t('lora.home.fromLook') }))]
  for (const a of h.cast) out.push(...attachedRows((a as { loras?: Attach[] }).loras).map((r) => ({ ...r, from: t('lora.home.fromActor', { x: a.name }) })))
  return out.filter((r) => !['krea', 'moss', 'flux2'].includes(r.model)).map((r) => ({ ...r, fits: r.model === fam }))
})
const whoModes = computed(() => [['auto', t('home.whoAuto')], ...MODES] as [string, string][])

// «Спрашивать меня»: what the level means for this video - the hero's pick only when a hero is drawn
const say = computed(() => {
  if (h.own) return t('home.scriptOwnNote')
  const base = t(`flow.say.${h.stops}`)
  if (h.stops !== 'key') return base
  return `${base} ${t(!h.castIds.length && h.hero ? 'flow.say.keyTwo' : 'flow.say.keyOne')} ${t('flow.say.wait')}`
})
</script>

<template>
  <section class="fl-flow h3-planx" :aria-label="t('home3.planAria')">
    <FlowNodes v-if="pro && h.planView === 'nodes'" />
    <FlowRibbon v-else :items="items" :selected="h.openStep || null" :interactive="pro" :label="t('flow.stepsAria')" @pick="press" />
    <p v-if="pro && h.planView === 'steps'" class="hv-mu fl-hint">{{ t('flow.stepsHint') }}</p>
    <p v-if="dropped" class="fl-drop" role="status"><Icon name="warn" :size="14" />{{ dropped }} <button type="button" class="link-btn" @click="dropped = ''">{{ t('home.got') }}</button></p>

    <div v-if="pro && h.openStep && h.planView === 'steps'" class="fl-panel" role="tabpanel" :aria-label="t(`flow.panel.${h.openStep}.h`)">
      <h3>{{ t(`flow.panel.${h.openStep}.h`) }}</h3>
      <p class="hv-mu">{{ t(`flow.panel.${h.openStep}.p`) }}</p>
      <template v-if="h.openStep === 'script'">
        <div class="fl-opt"><span>{{ t('flow.panel.script.by') }}</span>
          <span class="fl-seg" role="radiogroup" :aria-label="t('flow.panel.script.by')">
            <button type="button" role="radio" :aria-checked="!h.own" @click="h.own && h.toggle('write')">{{ t('flow.panel.script.writer') }}</button>
            <button type="button" role="radio" :aria-checked="h.own" @click="!h.own && h.toggle('write')">{{ t('flow.panel.script.own') }}</button></span>
          <span class="hv-mu">{{ t('flow.panel.script.ownHint') }}</span></div>
        <div v-if="!h.isClip" class="fl-opt"><span>{{ t('flow.panel.script.people') }} <HelpQ id="idea" term="Кто в кадре" /></span>
          <span class="fl-seg" role="radiogroup" :aria-label="t('flow.panel.script.people')">
            <button v-for="[m, l] in whoModes" :key="m" type="button" role="radio" :aria-checked="(f.who || 'auto') === m" :disabled="h.castIds.length > 0" @click="h.set('who', m)">{{ l }}</button></span>
          <span class="hv-mu">{{ t('home.whoNote') }}</span></div>
      </template>
      <template v-else-if="h.openStep === 'cast'">
        <div class="fl-opt"><span>{{ t('flow.panel.cast.actors') }}</span>
          <div class="fl-cast">
            <span v-for="a in h.cast" :key="a.id" class="h3-chip has fl-castc">
              <img v-if="h.actorFace(a)" :src="h.actorFace(a)" alt=""><Icon v-else name="user" :size="14" /><b>{{ a.name }}</b>
              <button type="button" class="hv-x" :aria-label="`${t('home.remove')}: ${a.name}`" :title="t('home.remove')" @click="h.dropActor(a.id)"><Icon name="close" :size="14" /></button></span>
            <button v-if="h.castIds.length < h.MAX_CAST" type="button" class="h3-chip" :aria-expanded="castOpen" aria-controls="fl-cast-list" @click="openCast"><Icon name="plus" :size="14" />{{ t('flow.panel.cast.add') }}</button>
            <small v-if="!h.cast.length" class="hv-mu">{{ t('flow.panel.cast.none2') }}</small>
            <div v-if="castOpen" id="fl-cast-list" class="fl-castpop">
              <input v-model="castQ" class="field-in" type="search" :placeholder="t('flow.panel.cast.search')" :aria-label="t('flow.panel.cast.search')" @keydown.esc="castOpen = false">
              <ActorRows :items="castRows" idp="fl-act" note @pick="pickCast" />
            </div>
          </div></div>
        <div class="fl-opt"><span>{{ t('flow.panel.cast.hero') }}</span>
          <span v-if="ready" class="fl-ok">{{ t('flow.panel.cast.ready') }}</span>
          <span v-else class="fl-seg" role="radiogroup" :aria-label="t('flow.panel.cast.hero')">
            <button type="button" role="radio" :aria-checked="h.hero" @click="!h.hero && h.toggle('hero')">{{ t('flow.panel.cast.tries') }}</button>
            <button type="button" role="radio" :aria-checked="!h.hero" @click="h.hero && h.toggle('hero')">{{ t('flow.panel.cast.none') }}</button></span></div>
        <div v-if="!ready && h.hero && textFams().length" class="fl-opt"><span>{{ t('flow.panel.cast.lora') }}</span>
          <RouteLora :kind="textFams()[0]" :model="h.videoId" :list="listOf(textFams()[0])" :label="loraLabel(textFams()[0])" @update:list="setList(textFams()[0], $event)" /></div>
        <div v-if="!ready" class="fl-opt"><span>{{ t('home.heroOwn') }}</span>
          <template v-if="!h.isClip"><div class="fl-words-in">
            <HeroKind :model-value="f.heroKind || 'person'" @update:model-value="h.set('heroKind', $event)" />
            <textarea class="field-in" rows="2" maxlength="1200" :aria-label="t('home.heroOwn')" :value="f.heroText || ''" :placeholder="t('home.heroOwnPh')" @input="h.set('heroText', ($event.target as HTMLTextAreaElement).value)" />
            <small class="hv-mu">{{ t('home.heroOwnNote') }}</small></div></template>
          <span v-else class="hv-mu">{{ t('flow.panel.cast.clipWords') }}</span></div>
      </template>
      <template v-else-if="h.openStep === 'places'">
        <div class="fl-opt"><span>{{ t('flow.panel.places.sw') }}</span>
          <span class="fl-seg" role="radiogroup" :aria-label="t('flow.panel.places.sw')">
            <button type="button" role="radio" :aria-checked="h.places" @click="!h.places && h.toggle('places')">{{ t('flow.panel.places.on') }}</button>
            <button type="button" role="radio" :aria-checked="!h.places" @click="h.places && h.toggle('places')">{{ t('flow.panel.places.off') }}</button></span>
          <span v-if="!h.frames" class="hv-mu">{{ t('flow.panel.frames.hint') }}</span></div>
        <div v-if="h.places && !(h.hero && !ready) && textFams().length" class="fl-opt"><span>{{ t('flow.panel.places.lora') }}</span>
          <RouteLora :kind="textFams()[0]" :model="h.videoId" :list="listOf(textFams()[0])" :label="loraLabel(textFams()[0])" @update:list="setList(textFams()[0], $event)" /></div>
      </template>
      <template v-else-if="h.openStep === 'frames'">
        <div class="fl-opt"><span>{{ t('flow.panel.frames.sw') }}</span>
          <span v-if="h.forced" class="hv-mu">{{ t('home.framesForced') }}</span>
          <span v-else class="fl-seg" role="radiogroup" :aria-label="t('flow.panel.frames.sw')">
            <button type="button" role="radio" :aria-checked="h.frames" @click="!h.frames && h.toggle('frames')">{{ t('flow.panel.frames.on') }}</button>
            <button type="button" role="radio" :aria-checked="!h.frames" @click="h.frames && h.toggle('frames')">{{ t('flow.panel.frames.off') }}</button></span>
          <span class="hv-mu">{{ t('flow.panel.frames.hint') }}</span></div>
        <div v-if="h.frames" class="fl-opt"><span>{{ t('flow.panel.frames.lora') }}</span>
          <RouteLora kind="flux2" :list="listOf('flux2')" :label="loraLabel('flux2')" @update:list="setList('flux2', $event)" /></div>
      </template>
      <template v-else-if="h.openStep === 'shoot'">
        <div class="fl-opt"><span>{{ t('flow.panel.shoot.lora') }}</span>
          <span v-for="r in autoLoras.filter((x) => x.fits)" :key="r.model + r.id" class="lx-auto"><b>{{ r.name }}</b> <small>{{ r.from }} · {{ (+r.strength).toFixed(2) }}</small></span>
          <span v-for="r in autoLoras.filter((x) => !x.fits)" :key="'n' + r.model + r.id" class="hv-mu lx-warn">{{ t('lora.home.notFit', { x: r.name, m: r.model_name }) }}</span>
          <RouteLora kind="video" :model="h.videoId" :list="listOf('video')" :label="loraLabel('video')" @update:list="setList('video', $event)" /></div>
        <div class="fl-opt"><span>{{ t('flow.panel.shoot.story') }}</span><span class="hv-mu">{{ t(h.stops === 'never' ? 'flow.panel.shoot.storyOff' : 'flow.panel.shoot.storyOn') }}</span></div>
      </template>
      <template v-else>
        <div class="fl-opt"><span>{{ t('flow.panel.edit.music') }} <HelpQ id="idea" term="Музыка и звук" /></span>
          <span v-if="h.isClip" class="hv-mu">{{ t('flow.panel.edit.clipMusic') }}</span>
          <template v-else><input class="field-in fl-music" :value="f.music" :placeholder="t('home.musicPh')" :aria-label="t('flow.panel.edit.music')" @input="h.set('music', ($event.target as HTMLInputElement).value)">
            <span class="hv-mu">{{ t('home.musicNote') }}</span></template></div>
        <div class="fl-opt"><span>{{ t('flow.panel.edit.out') }}</span><span class="hv-mu">{{ t('flow.panel.edit.outVal') }}</span></div>
      </template>
    </div>

    <div class="h3-stops">
      <span class="h3-sl" id="h3-stops-l"><Icon name="stops" :size="20" />{{ t('home3.stopsLabel') }}</span>
      <span class="fl-seg fl-stops" role="radiogroup" aria-labelledby="h3-stops-l">
        <button v-for="s in STOPS" :key="s" type="button" role="radio" :aria-checked="h.stops === s" @click="h.setStops(s)">{{ t(`flow.stops.${s}`) }}</button></span>
      <p>{{ say }}</p>
      <span v-if="pro" class="fl-seg" role="radiogroup" :aria-label="t('homemodes.viewAria')">
        <button v-for="v in (['steps', 'nodes'] as const)" :key="v" type="button" role="radio" :aria-checked="h.planView === v" @click="h.setPlanView(v)">{{ t(`homemodes.view${v === 'steps' ? 'Steps' : 'Nodes'}`) }}</button></span>
    </div>
  </section>
</template>
