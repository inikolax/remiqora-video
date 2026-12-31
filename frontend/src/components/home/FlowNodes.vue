<script setup lang="ts">
// The plan as the canvas's nodes: what the «Собрать на холсте» button will lay
// out from what is typed above - Идея → Сценарист → Сцены → Кадры → Съёмка → Монтаж, each with the ribbon step it belongs to
// (lib/flow.ts names, colour by the canvas's own node type), a «Герой» node for every hero (the actors, the photo or the
// words) joined to «Сцены» and «Кадры», a «Песня» node joined to «Монтаж». What is not given yet is a dashed node with a
// note. A view only: nothing is created and no LLM is called here. A step that does not run (the ribbon strikes it
// through) is dimmed here too.
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { FLOW_IDS, type FlowStep, STEP_COLOR, flowRuns, nodeStep } from '../../lib/flow'
import { injectHome } from '../../lib/useHome'

const h = injectHome()
const { t } = useI18n()

// the six nodes in a row: the node's own name, its canvas type (its colour), the step its caption names (null - an input)
const MAIN: { id: string; type: string; step: FlowStep | null }[] = [
  { id: 'idea', type: 'idea', step: null },
  { id: 'writer', type: 'writer', step: 'script' },
  { id: 'scenes', type: 'scene', step: 'script' },
  { id: 'frames', type: 'frame', step: 'frames' },
  { id: 'shoot', type: 'scene', step: 'shoot' },
  { id: 'montage', type: 'montage', step: 'edit' },
]
const runs = computed(() => flowRuns({ own: h.own, hero: h.hero, places: h.places, frames: h.frames, actors: h.castIds.length > 0, run: h.est && h.est.what !== 'beat' ? h.est.run : null }))
const color = (type: string) => { const s = type === 'scene' ? 'shoot' : nodeStep(type); return s ? STEP_COLOR[s] : '#8a8a9b' }
const stepNo = (s: FlowStep) => FLOW_IDS.indexOf(s) + 1
const cap = (s: FlowStep | null) => (s ? t('homemodes.nodeStep', { n: stepNo(s), step: t(`flow.step.${s}`) }) : t('homemodes.nodeIn'))
const main = computed(() => MAIN.filter((m) => !m.step || FLOW_IDS.includes(m.step)).map((m) => ({
  ...m, name: t(`homemodes.node.${m.id}`), cap: cap(m.step), color: color(m.type),
  off: m.id === 'writer' ? h.own : m.step === 'frames' || m.step === 'shoot' || m.step === 'edit' ? !runs.value[m.step] : false,
})))

// the heroes: the actors (a clip takes the first only, as the request does), else the photo as a hero, else the words
const heroes = computed(() => {
  const names = h.cast.map((a) => a.name)
  if (names.length) return (h.isClip ? names.slice(0, 1) : names).map((n, i) => ({ key: `a${i}`, name: n }))
  if (h.photo && (h.photoRole === 'hero' || h.what === 'clip_hero')) return [{ key: 'p', name: t('homemodes.nodeHeroPhoto') }]
  if (!h.isClip && (h.f.heroText || '').trim()) return [{ key: 'w', name: t('homemodes.nodeHeroWords') }]
  return []
})
const song = computed(() => h.song?.name || '')
</script>

<template>
  <div class="fn" role="group" :aria-label="t('homemodes.nodesAria')">
    <div class="fn-scroll"><div class="fn-map" :data-heroes="heroes.length || undefined">
      <div class="fn-heroes">
        <template v-if="heroes.length">
          <div v-for="x in heroes" :key="x.key" class="fn-node fn-hero" :style="{ '--c': STEP_COLOR.cast }" :title="x.name">
            <span class="fn-n"><i /><span class="fn-t">{{ x.name }}</span></span><span class="fn-s"><span class="fn-t">{{ cap('cast') }}</span></span></div>
        </template>
        <template v-else>
          <div class="fn-node fn-hero fn-soon" :style="{ '--c': STEP_COLOR.cast }"><span class="fn-n"><i /><span class="fn-t">{{ t('homemodes.node.hero') }}</span></span><span class="fn-s"><span class="fn-t">{{ cap('cast') }}</span></span></div>
          <span class="fn-note">{{ t('homemodes.nodeHeroSoon') }}</span>
        </template>
      </div>
      <div class="fn-bus" :class="{ dash: !heroes.length }" aria-hidden="true" />
      <div class="fn-main">
        <div v-for="m in main" :key="m.id" class="fn-node fn-m" :class="{ off: m.off }" :style="{ '--c': m.color }" :title="`${m.name} · ${m.cap}`">
          <span class="fn-n"><i /><span class="fn-t">{{ m.name }}</span></span><span class="fn-s"><span class="fn-t">{{ m.cap }}</span></span></div>
      </div>
      <div class="fn-stem" :class="{ dash: !song }" aria-hidden="true" />
      <div class="fn-songrow">
        <span v-if="!song" class="fn-note">{{ t('homemodes.nodeSongSoon') }}</span>
        <div class="fn-node fn-song" :class="{ 'fn-soon': !song }" :style="{ '--c': '#fb923c' }" :title="song || undefined">
          <span class="fn-n"><i /><span class="fn-t">{{ song || t('homemodes.node.song') }}</span></span><span class="fn-s"><span class="fn-t">{{ cap('edit') }}</span></span></div>
      </div>
    </div></div>
    <p class="fn-cap">{{ t('homemodes.nodesCap') }}</p>
  </div>
</template>
