<script setup lang="ts">
// «Сценарий» as sentences (stage 3 of the creation flow): every scene a row that reads
// Кто · Где · что происходит · Как снято, the joint to the scene before between the rows («продолжает сцену N» /
// «начинается заново»). A token opens a small popover (FlowPop) to change its value; the action is edited in place.
// Who, where and how rebuild the prompt by themselves on the save (check.plan, no writer); the action's words mark the
// prompt old, and the writer puts them into English only by «Обновить промт» (or by itself before «Снять»). A row
// dragged by its grip moves the scene (the plan's order, saved as any edit). «подробно» opens the scene's own page.
// A clip's row (stage 5) is tied to the song: its time and length (the song's, locked), the
// words sung in it in quotes, its part of the song, and «поёт / без пения» (lib/clipScene.ts); the row under the
// playhead is lit (`cur`), a click on the time plays from there.
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import Icon from '../Icon.vue'
import FlowPop from './FlowPop.vue'
import { P, liveWriter, rewrite, scheduleSave } from '../../lib/project'
import { foundOf, isRaw, problemsOf, shotPng, takesOf } from '../../lib/board'
import { CAMERAS, FRAMINGS } from '../../lib/consts'
import { CAMERA_IDS, FRAMING_IDS, heroLabel, heroPic, howText, jointOf, lensOf, nobody, placeOf, placesOf, secsOf, setHow, setPlace, setStart, setWhat, toggleWho, whoOf } from '../../lib/sceneSentence'
import { dec, mmss } from '../../lib/format'
import { canSing, isSinging, sceneAt, setSinging, sungText } from '../../lib/clipScene'
import type { Plan, Scene } from '../../lib/types'

const { t } = useI18n()
const props = defineProps<{ p: Plan; cur?: number }>()
const emit = defineEmits<{ open: [i: number]; add: [after: number, kind: 'continue' | 'new']; move: [from: number, to: number]; play: [i: number] }>()
// «Свой промт» on every row: the scene's prompt goes to the model as the user writes it (prompts.is_raw); its editor
// opens on the scene's page
function toRaw(s: Scene) {
  Object.assign(s, { raw: s.prompt || '', locked: true, source: 'user' })
  delete s.raw_ru
  scheduleSave()
  emit('open', s.index)
}
const PARTS = ['intro', 'groove', 'break', 'drop', 'outro', 'chorus']
const partOf = (s: Scene) => (s.part ? (PARTS.includes(s.part) ? t(`idea.part.${s.part}`) : String(s.part)) : '')
const singTitle = (s: Scene) => (isSinging(s) ? t('scn.clip.singOn') : canSing(props.p, s) ? t('scn.clip.singOff') : t('scn.clip.cantSing'))
const pid = computed(() => P.proj?.id || "")
const writer = computed(() => liveWriter(pid.value))
const thumb = (s: Scene) => shotPng(s.index) || (s.start_photo ? `/api/projects/${pid.value}/files/${s.start_photo}` : null)
const takes = (s: Scene) => takesOf(s).filter((x) => x.cached).length
const notes = (s: Scene) => !!problemsOf(s) || foundOf(s.index).length > 0
const secs = (s: Scene) => dec((Math.round(secsOf(s) * 10) / 10).toString())

// the popover: which token of which scene
const anchor = ref<HTMLElement | null>(null)
const pop = ref<{ kind: 'who' | 'where' | 'how'; i: number } | null>(null)
const popScene = computed(() => (pop.value ? props.p.scenes[pop.value.i] : null))
function open(e: Event, kind: 'who' | 'where' | 'how', i: number) {
  const el = e.currentTarget as HTMLElement
  if (anchor.value === el) { close(); return }
  anchor.value = el; pop.value = { kind, i }
}
function close() { anchor.value = null; pop.value = null }
// «промт собран заново»: said under the row a token changed, until another edit
const rebuilt = ref<string | null>(null)
const mark = (s: Scene) => { rebuilt.value = s.id || String(s.index) }
const isRebuilt = (s: Scene) => rebuilt.value === (s.id || String(s.index))
function who(n: number) { const s = popScene.value!; toggleWho(props.p, s, n); mark(s) }
function noOne() { const s = popScene.value!; nobody(s); mark(s); close() }
async function where(id: string | null) { const s = popScene.value!; close(); if (await setPlace(s, id)) mark(s) }
function how(k: 'framing' | 'camera' | 'seconds', v: string | number) { const s = popScene.value!; setHow(props.p, s, k, v); mark(s) }

// the action, edited in place: Enter or leaving the field keeps it, Esc puts it back
function whatDone(e: Event, s: Scene) {
  const el = e.target as HTMLElement
  if (!setWhat(s, el.innerText)) el.innerText = s.ru || ''
  else if (isRebuilt(s)) rebuilt.value = null
}
function whatKey(e: KeyboardEvent, s: Scene) {
  if (e.key === 'Enter') { e.preventDefault(); (e.target as HTMLElement).blur() }
  else if (e.key === 'Escape') { (e.target as HTMLElement).innerText = s.ru || ''; (e.target as HTMLElement).blur() }
}

// a row dragged by its grip onto another moves the scene there
const from = ref<number | null>(null)
const over = ref<number | null>(null)
function drop(i: number) {
  const a = from.value
  from.value = null; over.value = null
  if (a !== null && a !== i) emit('move', a, a < i ? i + 1 : i)
}
</script>

<template>
  <div class="sr-list">
    <template v-for="s in p.scenes" :key="s.id || s.index">
      <!-- the joint to the scene before -->
      <div v-if="jointOf(p, s)?.from" class="sr-joint"><Icon name="link" :size="15" />{{ t('scn.continues', { n: jointOf(p, s)!.from }) }}
        <button type="button" class="sr-link" @click="setStart(s, 'new')">{{ t('scn.startAnew') }}</button></div>
      <div v-else-if="s.index > 0" class="sr-gap"><span class="sr-anew">{{ t('scn.anew') }}</span>
        <button type="button" class="sr-link" :title="t('scn.continueTitle', { n: s.index })" @click="setStart(s, 'continue')">{{ t('scn.continueBtn', { n: s.index }) }}</button>
        <button v-if="!p.clip" type="button" class="sr-add" @click="emit('add', s.index - 1, 'new')">{{ t('scn.addHere') }}</button></div>

      <article class="sr" :class="{ over: over === s.index, sel: P.sel === s.index, now: cur === s.index, clip: !!p.clip }" :data-i="s.index"
        @dragover.prevent="over = s.index" @dragleave="over === s.index && (over = null)" @drop.prevent="drop(s.index)">
        <span class="sr-grip" draggable="true" :title="t('scn.drag')" :aria-label="t('scn.drag')" @dragstart="from = s.index" @dragend="from = null; over = null"><Icon name="grip" :size="16" /></span>
        <button type="button" class="sr-th" :aria-label="t('scn.openN', { n: s.index + 1 })" @click="emit('open', s.index)">
          <img v-if="thumb(s)" :src="thumb(s)!" alt="" loading="lazy"><span class="sr-none" v-else><Icon name="film" :size="18" /></span><b>{{ s.index + 1 }}</b></button>

        <div v-if="isRaw(s)" class="sr-sent"><p v-if="p.clip" class="sr-lyric" :class="{ none: !sungText(s) }">{{ sungText(s) ? `«${sungText(s)}»` : t('scn.clip.noWords') }}</p><span class="sr-raw">{{ t('scn.raw') }}</span><span class="sr-what ro">{{ s.raw_ru || s.raw || '—' }}</span></div>
        <div v-else class="sr-sent">
          <p v-if="p.clip" class="sr-lyric" :class="{ none: !sungText(s) }">{{ sungText(s) ? `«${sungText(s)}»` : t('scn.clip.noWords') }}</p>
          <!-- Кто -->
          <button v-if="p.mode !== 'none'" type="button" class="sr-tok" :disabled="!whoOf(p, s).editable" :title="whoOf(p, s).editable ? t('scn.whoTitle') : t('scn.asScene', { n: (whoOf(p, s).from ?? 0) + 1 })"
            :aria-expanded="pop?.kind === 'who' && pop.i === s.index" @click="open($event, 'who', s.index)">
            <template v-if="whoOf(p, s).list.length"><template v-for="n in whoOf(p, s).list.slice(0, 3)" :key="n"><img v-if="heroPic(p, n - 1)" :src="heroPic(p, n - 1)!" alt=""><span>{{ heroLabel(p, n - 1) }}</span></template></template>
            <span v-else class="muted">{{ t('scn.nobody') }}</span><Icon v-if="whoOf(p, s).editable" name="down" :size="13" /></button>
          <!-- Где -->
          <button type="button" class="sr-tok cam" :disabled="!placeOf(p, s).own || !placesOf(p).length" :title="!placeOf(p, s).own ? t('scn.asScene', { n: (placeOf(p, s).from ?? 0) + 1 }) : placesOf(p).length ? t('scn.whereTitle') : t('scn.noPlaces')"
            :aria-expanded="pop?.kind === 'where' && pop.i === s.index" @click="open($event, 'where', s.index)">
            <Icon name="pin" :size="14" /><span class="sr-place">{{ placeOf(p, s).place?.name_ru || placeOf(p, s).words || t('scn.noPlace') }}</span></button>
          <!-- что происходит -->
          <span class="sr-what" contenteditable="plaintext-only" spellcheck="false" role="textbox" :aria-label="t('scn.what')" @blur="whatDone($event, s)" @keydown="whatKey($event, s)" v-text="s.ru" />
          <!-- Как снято -->
          <button type="button" class="sr-tok cam" :title="t('scn.howTitle')" :aria-expanded="pop?.kind === 'how' && pop.i === s.index" @click="open($event, 'how', s.index)">
            <Icon name="camera" :size="14" /><span>{{ howText(s) }}</span><Icon name="down" :size="13" /></button>
          <span v-if="s.ru_dirty" class="sr-note warn"><Icon name="warn" :size="13" />{{ t('scn.promptOld') }}
            <button type="button" class="sr-link" :disabled="!!writer" @click="rewrite('translate', [s.index])">{{ t('scn.promptUpdate') }}</button></span>
          <span v-else-if="isRebuilt(s)" class="sr-note ok"><Icon name="check" :size="13" />{{ t('scn.promptRebuilt') }}</span>
        </div>

        <div v-if="p.clip" class="sr-side">
          <button type="button" class="sr-time" :title="t('scn.clip.timeTitle')" @click="emit('play', s.index)"><b>{{ mmss(sceneAt(p, s)) }}</b> · {{ secs(s) }} {{ t('common.s') }}<Icon name="lock" :size="11" /></button>
          <span v-if="partOf(s)" class="sr-part" :class="{ loud: s.loud }">{{ partOf(s) }}</span>
          <button v-if="p.mode !== 'none' && s.shot !== 'insert'" type="button" class="sr-sing" :aria-pressed="isSinging(s)" :disabled="!isSinging(s) && !canSing(p, s)"
            :title="singTitle(s)" @click="setSinging(p, s, !isSinging(s))"><Icon name="mic" :size="13" />{{ isSinging(s) ? t('scn.clip.sings') : t('scn.clip.noSing') }}</button>
          <span v-else-if="s.shot === 'insert'" class="sr-part" :title="t('board.shot.insertTip')">{{ t('board.shot.insert') }}</span>
          <span>{{ takes(s) ? t('scn.takes', { n: takes(s) }) : t('scn.notShot') }}</span>
          <button v-if="!isRaw(s)" type="button" class="sr-link" :title="t('board.insp.toRawTitle', { m: t('board.insp.theModel') })" @click="toRaw(s)">{{ t('board.insp.toRawShort') }}</button>
          <button type="button" class="sr-link" @click="emit('open', s.index)">{{ t('scn.detail') }}</button></div>
        <div v-else class="sr-side"><b>{{ secs(s) }} {{ t('common.s') }}</b>
          <span>{{ takes(s) ? t('scn.takes', { n: takes(s) }) : t('scn.notShot') }}</span>
          <span v-if="notes(s)" class="sr-warn" :title="problemsOf(s)"><Icon name="warn" :size="13" />{{ t('scn.notes') }}</span>
          <button v-if="!isRaw(s)" type="button" class="sr-link" :title="t('board.insp.toRawTitle', { m: t('board.insp.theModel') })" @click="toRaw(s)">{{ t('board.insp.toRawShort') }}</button>
          <button type="button" class="sr-link" @click="emit('open', s.index)">{{ t('scn.detail') }}</button></div>
      </article>
    </template>
    <div class="sr-gap end"><button v-if="!p.clip" type="button" class="sr-add" @click="emit('add', p.scenes.length - 1, 'continue')">{{ t('scn.addEnd') }}</button></div>

    <FlowPop :anchor="anchor" :label="pop ? t(`scn.pop.${pop.kind}`) : ''" @close="close">
      <template v-if="pop && popScene">
        <template v-if="pop.kind === 'who'">
          <h4 class="pp-h">{{ t('scn.pop.who') }}</h4>
          <button v-for="(_c, k) in (p.cast || [])" :key="k" type="button" class="pp-o" :aria-pressed="!whoOf(p, popScene).everyone && whoOf(p, popScene).list.includes(k + 1)" @click="who(k + 1)">
            <img v-if="heroPic(p, k)" :src="heroPic(p, k)!" alt=""><span v-else class="pp-nopic"><Icon name="user" :size="14" /></span>{{ heroLabel(p, k) }}</button>
          <p v-if="p.mode === 'several' && whoOf(p, popScene).everyone" class="pp-empty">{{ t('scn.everyone') }}</p>
          <button v-if="p.mode === 'one'" type="button" class="pp-o" :aria-pressed="!whoOf(p, popScene).list.length" @click="noOne">{{ t('scn.nobodyOpt') }}</button>
          <router-link class="pp-o pp-link" :to="{ query: { step: 'cast' } }"><Icon name="users" :size="16" />{{ t('scn.toCast') }}</router-link>
        </template>
        <template v-else-if="pop.kind === 'where'">
          <h4 class="pp-h">{{ t('scn.pop.where') }}</h4>
          <button v-for="x in placesOf(p)" :key="x.id" type="button" class="pp-o" :aria-pressed="popScene.place === x.id" @click="where(x.id)">{{ x.name_ru || x.en }}<small v-if="!x.photo">{{ t('board.insp.placeNoPic') }}</small></button>
          <button type="button" class="pp-o" :aria-pressed="!popScene.place" @click="where(null)">{{ t('scn.noPlaceOpt') }}</button>
          <router-link class="pp-o pp-link" :to="{ query: { step: 'places' } }"><Icon name="scenery" :size="16" />{{ t('scn.toPlaces') }}</router-link>
        </template>
        <template v-else>
          <h4 class="pp-h">{{ t('scn.pop.framing') }}</h4>
          <button v-for="k in FRAMING_IDS" :key="k" type="button" class="pp-o" :aria-pressed="(popScene.framing || 'medium') === k" @click="how('framing', k)">{{ FRAMINGS[k] }}</button>
          <h4 class="pp-h">{{ t('scn.pop.camera') }}</h4>
          <div class="pp-scroll"><button v-for="k in CAMERA_IDS" :key="k" type="button" class="pp-o" :aria-pressed="(popScene.camera || 'static') === k" @click="how('camera', k)">{{ CAMERAS[k] }}</button></div>
          <template v-if="lensOf(p, popScene).length > 1">
            <h4 class="pp-h">{{ t('scn.pop.length') }}</h4>
            <div class="pp-seg"><button v-for="x in lensOf(p, popScene)" :key="x" type="button" :aria-pressed="secsOf(popScene) === x" @click="how('seconds', x)">{{ x }} {{ t('common.s') }}</button></div>
          </template>
          <p v-else-if="p.clip" class="pp-empty">{{ t('scn.clipLen') }}</p>
        </template>
      </template>
    </FlowPop>
  </div>
</template>
