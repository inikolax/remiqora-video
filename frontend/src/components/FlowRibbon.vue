<script setup lang="ts">
// The ribbon of the six steps (lib/flow.ts: Сценарий → Состав → Места → Кадры → Съёмка → Монтаж), one for every
// screen: the home's before the start (FlowSteps.vue: each step's time, a stop mark, a step that does not run struck
// through) and the video's own after it (VideoFlow.vue: done ✓, going on, waiting for you, not yet, «устарело» !).
// Each step is its tile (StepMark.vue: the tile is the frame, the state is drawn on it; lib/flow.ts markStates maps
// the ribbon's words onto the tiles' states), its name and its fact. A step is a tab: pressing it opens its panel
// below (where the screen has panels).
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import Icon from './Icon.vue'
import StepMark from './StepMark.vue'
import { type FlowStep, markStates } from '../lib/flow'

export type RibbonItem = { id: FlowStep; name: string; fact: string; st: string; title?: string; note?: boolean }
const props = defineProps<{ items: RibbonItem[]; selected?: FlowStep | null; interactive?: boolean; label: string }>()
const emit = defineEmits<{ pick: [FlowStep] }>()
const { t } = useI18n()
const stateWord = (st: string) => (['done', 'run', 'wait', 'stale', 'off', 'ready', 'stop'].includes(st) ? t(`flow.v.st.${st}`) : t('flow.v.st.todo'))
// on a phone the ribbon is wider than the screen: the open step is brought into it, the page itself does not move
const box = ref<HTMLElement | null>(null)
watch(() => [props.selected, box.value], () => {
  const el = box.value, tab = el?.children[props.items.findIndex((s) => s.id === props.selected)] as HTMLElement | undefined
  if (el && tab && el.scrollWidth > el.clientWidth) el.scrollLeft = tab.offsetLeft - el.offsetLeft - (el.clientWidth - tab.offsetWidth) / 2
}, { flush: 'post' })
const marks = computed(() => markStates(props.items.map((s) => s.st)))
</script>

<template>
  <div ref="box" class="fl-steps" role="tablist" :aria-label="label">
    <button v-for="(s, i) in items" :key="s.id" type="button" class="fl-step" role="tab" :data-st="s.st" :aria-selected="!!interactive && selected === s.id"
      :aria-disabled="!interactive || undefined" :tabindex="interactive ? 0 : -1" :title="s.title" @click="interactive && emit('pick', s.id)">
      <StepMark class="fl-mark" :step="s.id" :state="marks[i].state" :stop="marks[i].stop" :label="stateWord(s.st)" />
      <span class="fl-nm">{{ s.name }}</span>
      <span class="fl-f" :class="{ 'fl-warn': s.note }"><Icon v-if="s.note" name="warn" :size="12" />{{ s.fact }}</span></button>
  </div>
</template>
