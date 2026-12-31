<script setup lang="ts">
// The plan's line, the home form's «Что будет дальше»: the six steps as named tiles joined by short lines
// (StepMark.vue; the first to come outlined in its colour, «Состав» done when Library actors are cast, a step that does
// not run struck through, a pause badge where the studio stops), one sentence - the time on this computer (the
// server's estimate) and how many times the studio will ask - and «Настроить план», which opens the plan in detail
// (FlowSteps.vue: the ribbon with the facts, «Спрашивать меня», in «Профи» the steps' settings and «Шаги | Узлы»). Open
// by default in «Профи»; the toggle is remembered (useHome planOpen). While «Сделать ролик» runs here, its bar stands in
// the line's place.
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import StepMark from '../StepMark.vue'
import StageBar from '../StageBar.vue'
import FlowSteps from './FlowSteps.vue'
import { long } from '../../lib/format'
import { readyAt } from '../../lib/resume'
import { FLOW_IDS, markStates } from '../../lib/flow'
import { modeName } from '../../lib/consts'
import { modelName } from '../../lib/store'
import { picFams } from '../../lib/loraCatalog'
import { injectHome } from '../../lib/useHome'

const h = injectHome()
const { t } = useI18n()

// before anything is given every step waits (grey); then the ribbon's own rule (lib/flow.ts markStates)
const marks = computed(() => {
  const sts = FLOW_IDS.map((s) => h.flowSt[s])
  return h.what ? markStates(sts) : sts.map((s) => ({ state: s === 'off' ? 'off' as const : 'wait' as const, stop: false }))
})
const word = (st: string) => t(`home3.mark.${st}`)
const tiles = computed(() => FLOW_IDS.map((s, i) => ({ id: s, ...marks.value[i], label: `${t(`flow.step.${s}`)}: ${word(marks.value[i].state)}${marks.value[i].stop ? ` · ${t('flow.v.st.stop')}` : ''}` })))

// the sentence: «Около 14 минут на этом компьютере. Сначала добавьте песню. Студия спросит вас дважды: …»
const base = computed(() => (h.est ? h.est.total - (h.est.spare || 0) : 0))
const time = computed(() => (h.what && h.est ? t(h.est.rough ? 'home3.rough' : 'home3.about', { t: long(base.value) }) : ''))
// the spare for retakes, and the hour - only when the studio goes to the end by itself
const more = computed(() => {
  const e = h.est
  if (!time.value || !e) return ''
  return [e.spare && long(e.total) !== long(base.value) ? t('home3.withSpare', { t: long(e.total) }) : '', h.stops === 'never' && !h.own ? t('home3.readyBy', { at: readyAt(e.total) }) : ''].filter(Boolean).join(' ')
})
const where = computed(() => (h.est?.gpu ? t('home3.onGpu', { gpu: h.est.gpu }) : t('home3.here')))
const asks = computed(() => {
  if (h.own) return t('home3.ask.own')
  if (h.stops === 'never') return t('home3.ask.never')
  if (h.stops === 'every') return t('home3.ask.every')
  return t(h.castIds.length ? 'home3.ask.oneCast' : h.hero ? 'home3.ask.two' : 'home3.ask.one')
})
const rest = computed(() => [
  !time.value ? t('home3.lead') : '',
  h.need === 'song' ? t('home3.firstSong') : h.need === 'photo' ? t('home3.firstPhoto') : '',
  asks.value,
].filter(Boolean).join(' '))

// «Просто»: what «Профи» chose that this view does not show but the video takes (useHome proHidden) - said, with a way there
const proText = computed(() => {
  if (h.mode !== 'easy' || !h.proHidden.length) return ''
  const f = h.f, n = (f.loras || []).length + picFams().reduce((s, m) => s + (f.picLoras?.[m] || []).length, 0)
  const music = (f.music || '').trim()
  const one = (k: string) => t(`homemodes.proLeftItem.${k}`, { m: modelName(h.videoId), w: modeName(f.who || '').toLowerCase(), x: music.length > 30 ? `${music.slice(0, 30)}…` : music, n })
  return t('homemodes.proLeft', { list: h.proHidden.map(one).join(', ') })
})
</script>

<template>
  <div class="h3-planw">
    <StageBar v-if="h.showBar" :job-id="h.job!.id" @again="h.make" />
    <template v-else>
      <div class="h3-plan">
        <ol class="h3-track" :aria-label="t('home3.trackAria')">
          <li v-for="x in tiles" :key="x.id"><StepMark :step="x.id" :state="x.state" :stop="x.stop" :label="x.label" /><span class="f5-sn" aria-hidden="true">{{ t(`flow.step.${x.id}`) }}</span></li>
        </ol>
        <p aria-live="polite"><template v-if="time"><b>{{ time }}</b> {{ where + ' ' }}{{ more ? more + ' ' : '' }}</template>{{ rest }}</p>
        <button type="button" class="h3-lnk" :aria-expanded="h.planOpen" aria-controls="h3-planx" @click="h.togglePlan">{{ h.planOpen ? t('home3.planClose') : t('home3.planOpen') }}</button>
      </div>
      <p v-if="proText" class="hv-mu h3-proleft">{{ proText }} <button type="button" class="link-btn" @click="h.setMode('pro')">{{ t('homemodes.proLeftOpen') }}</button></p>
      <div v-show="h.planOpen" id="h3-planx"><FlowSteps /></div>
    </template>
  </div>
</template>
